"""Shadow news check: StarNet reads company news for each paper buy and says KEEP, SKIP or UNKNOWN.

Flow (paper mode only, off by default):
1. The engine has decided to buy and the risk engine approved it. Before the order is placed, `on_buy` saves
   StockPilot's original decision (a `starnet_candidates` row) and, for the first candidate of that ticker that
   day, the exact research request (`starnet_requests`, with its Idempotency-Key and request body).
2. One background worker sends that request to ONE StarNet agent. The engine thread never waits on it, and the
   answer never touches an order.
3. The answer is checked here, not just trusted: a KEEP or SKIP without a source URL, a publication time, or with
   a source published after the decision time (or older than the freshness window) is downgraded to UNKNOWN.
4. `summarize` joins every candidate with what StockPilot's normal exit did with the trade. A SKIP counts as
   actionable only when it arrived before the paper entry filled; later answers are reported separately as late.

Charges: one request per ticker per day. Retries and restarts resend the SAME key and body, which StarNet
answers from its durable reservation instead of running the task again. A request StarNet reports as interrupted
(409) is not repeated.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from ..clock import ET
from ..config import StarNetSettings
from ..storage.db import Database, from_iso, to_iso
from .client import StarNetClient, StarNetError

log = logging.getLogger(__name__)

VERDICTS = ("KEEP", "SKIP", "UNKNOWN")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS starnet_requests(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  purpose TEXT NOT NULL DEFAULT 'candidate',
  idempotency_key TEXT NOT NULL UNIQUE,
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  decision_time TEXT NOT NULL,
  created_at TEXT NOT NULL,
  agent TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  reached INTEGER NOT NULL DEFAULT 0,
  first_sent_at TEXT,
  received_at TEXT,
  response_seconds REAL,
  starnet_status TEXT,
  starnet_version TEXT,
  endpoint TEXT,
  verdict TEXT,
  verdict_raw TEXT,
  reason TEXT,
  source_url TEXT,
  source_title TEXT,
  source_published_at TEXT,
  validation_note TEXT,
  error_kind TEXT,
  error TEXT,
  prompt_tokens INTEGER,
  completion_tokens INTEGER,
  cost_usd REAL,
  run_id TEXT,
  raw TEXT
);
CREATE INDEX IF NOT EXISTS ix_starnet_req_day ON starnet_requests(session_date, symbol);
CREATE TABLE IF NOT EXISTS starnet_candidates(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id INTEGER,
  trade_id INTEGER,
  signal_id INTEGER,
  mode TEXT NOT NULL,
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  strategy TEXT NOT NULL,
  decision_time TEXT NOT NULL,
  original_decision TEXT NOT NULL,
  reused INTEGER NOT NULL DEFAULT 0,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_starnet_cand_trade ON starnet_candidates(trade_id);
"""

# what the agent must return; StarNet validates the final answer against it (response_format json_schema)
ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "reason", "source_url", "source_title", "source_published_at"],
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "reason": {"type": "string", "maxLength": 600},
        "source_url": {"type": ["string", "null"], "maxLength": 2000},
        "source_title": {"type": ["string", "null"], "maxLength": 300},
        "source_published_at": {"type": ["string", "null"], "maxLength": 64},
    },
}

SYSTEM_PROMPT = """You are a narrow news-check research agent for a PAPER-trading experiment (fake money). \
A trading program is about to buy a US stock for an intraday move. Your only job: check recent company news and \
say whether there is specific, sourced negative information that a buyer should know about.

Rules:
1. Use ONLY information published at or before the decision time given below. Ignore anything published later, \
including articles explaining today's price move after that time.
2. Prefer primary sources: the company's investor-relations press releases and its SEC filings on sec.gov \
(8-K, 10-Q, 10-K, 6-K, S-3/424B offerings). Use news sites mainly to find those.
3. Look at the last {max_age} days for company-specific facts, for example: guidance or a forecast cut (even when \
the quarter itself beat), a share offering or dilution, an investigation or lawsuit, a downgrade with a stated \
reason, a failed trial, a delisting notice, a terminated deal, an executive departure.
4. Verdict:
   - SKIP: only when you found such specific negative information, published before the decision time, in a source \
you actually opened. Cite that source.
   - KEEP: you found the relevant recent company news, published before the decision time, and it contains no such \
negative information. Cite it.
   - UNKNOWN: everything else: nothing recent found, the publication time is unclear, the source is stale, the \
evidence is ambiguous, or pages would not load. Never guess.
5. Be quick (a few searches and page reads). Do not place orders, contact anyone, or write files.
6. Reply with ONLY one JSON object, no other text: {{"verdict": "KEEP"|"SKIP"|"UNKNOWN", "reason": one or two \
sentences naming the specific fact (max 300 characters), "source_url": the URL or null, "source_title": its title \
or null, "source_published_at": its publication time in ISO 8601 with a UTC offset (for example \
2026-11-04T16:05:00-05:00), or null}}."""


def build_task(symbol: str, decision_time: datetime, setup: dict, max_age_days: int) -> tuple[str, str]:
    et = decision_time.astimezone(ET)
    utc = decision_time.astimezone(timezone.utc)
    lines = [
        f"Ticker: {symbol}",
        f"Decision time: {et:%Y-%m-%d %H:%M:%S} New York time ({utc:%Y-%m-%dT%H:%M:%SZ}). "
        "Only news published at or before this moment counts.",
        f"Setup StockPilot would buy: {setup.get('strategy_name') or setup.get('strategy')}",
    ]
    if setup.get("price"):
        lines.append(f"Price at decision: ${setup['price']:.2f} · stop ${setup.get('stop', 0):.2f} · "
                     f"target ${setup.get('target', 0):.2f}")
    if setup.get("change_today_pct") is not None:
        lines.append(f"Move today so far: {setup['change_today_pct']:+.2f}%")
    if setup.get("reasons"):
        lines.append("Why it triggered: " + "; ".join(str(r) for r in setup["reasons"][:4]))
    lines.append("Check the company's recent news and filings and answer with the JSON object only.")
    return SYSTEM_PROMPT.format(max_age=max_age_days), "\n".join(lines)


def request_body(agent: str, system: str, user: str) -> dict:
    return {
        "model": agent or "starnet-agent",
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "news_check", "schema": ANSWER_SCHEMA}},
    }


# ---------------------------------------------------------------------------------------------- validation
def parse_answer(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):] if "{" in text else text
    if not text.startswith("{") and "{" in text:
        text = text[text.find("{"):text.rfind("}") + 1]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("answer is not a JSON object")
    return data


def _parse_time(s: Any) -> tuple[Optional[datetime], bool]:
    """-> (time, precise). A bare date is not precise enough to prove it came before an intraday decision."""
    if not s or not isinstance(s, str):
        return None, False
    s = s.strip()
    try:
        if len(s) == 10:
            d = datetime.fromisoformat(s)
            return d.replace(tzinfo=ET), False
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ET), False   # no offset given: assume New York time, but not proof
    return dt, True


_PLACEHOLDERS = {"", "null", "none", "n/a", "na", "unknown", "not available", "-"}


def _text(v: Any) -> str:
    """A string field, with the placeholders small models write instead of JSON null treated as missing."""
    s = v.strip() if isinstance(v, str) else ""
    return "" if s.lower() in _PLACEHOLDERS else s


def _link(url: Any) -> str:
    """Only an http(s) address is shown as a clickable source."""
    s = _text(url)
    u = urlparse(s) if s else None
    return s if u and u.scheme in ("http", "https") and u.netloc else ""


def validate_answer(data: dict, decision_time: datetime, max_age_days: int) -> dict:
    """The host's own check. Returns {verdict, raw_verdict, reason, source_url, source_title, published_at, note}."""
    raw = str(data.get("verdict") or "").strip().upper()
    reason = str(data.get("reason") or "").strip()[:600]
    url = _text(data.get("source_url"))
    title = _text(data.get("source_title"))[:300]
    pub, precise = _parse_time(_text(data.get("source_published_at")))
    out = {"verdict": raw if raw in VERDICTS else "UNKNOWN", "raw_verdict": raw, "reason": reason,
           "source_url": url, "source_title": title,
           "published_at": to_iso(pub) if pub else None, "note": ""}
    if raw not in VERDICTS:
        out["note"] = f"unrecognized verdict {raw!r}"
        return out
    if raw == "UNKNOWN":
        return out
    problems = []
    u = urlparse(out["source_url"]) if out["source_url"] else None
    if not u or u.scheme not in ("http", "https") or not u.netloc:
        problems.append("no source link")
    if pub is None:
        problems.append("no publication time")
    elif pub > decision_time:
        problems.append("source published after the decision time")
    elif not precise and pub.date() >= decision_time.astimezone(ET).date():
        problems.append("publication time too vague to prove it came before the decision")
    elif decision_time - pub > timedelta(days=max_age_days):
        problems.append(f"source older than {max_age_days} days")
    if raw == "SKIP" and not reason:
        problems.append("no reason given")
    if problems:
        out["verdict"] = "UNKNOWN"
        out["note"] = f"{raw} downgraded to UNKNOWN: " + ", ".join(problems)
    return out


# ---------------------------------------------------------------------------------------------- worker
class NewsCheck:
    """Owned by the trading engine. `on_buy` runs on the engine thread (two small database writes); all StarNet
    traffic happens on one background worker thread."""

    MAX_ATTEMPTS = 3
    RETRY_DELAYS = (5.0, 20.0)

    def __init__(self, db: Database, settings: Callable[[], StarNetSettings], now: Callable[[], datetime], *,
                 api_key: Callable[[], Optional[str]] = lambda: None,
                 client_factory: Optional[Callable[[StarNetSettings, str], StarNetClient]] = None,
                 sleep: Callable[[float], None] = lambda s: threading.Event().wait(s)):
        self.db = db
        self.settings = settings
        self.now = now
        self.api_key = api_key
        self.client_factory = client_factory or (lambda s, k: StarNetClient(s.address, k, timeout_s=s.timeout_seconds))
        self.sleep = sleep
        self.notes: "queue.Queue[tuple[str, str, str, Optional[str]]]" = queue.Queue()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="starnet")
        self._inflight: set[int] = set()
        self._futures: list = []
        self._lock = threading.Lock()
        self._client: Optional[StarNetClient] = None
        self._client_sig: tuple = ()
        self.last_error = ""
        with db._lock:
            db._conn.executescript(SCHEMA_SQL)

    # ------------------------------------------------------------------ engine-thread API
    def on_buy(self, *, mode: str, symbol: str, strategy: str, strategy_name: str, decision_time: datetime,
               trade_id: int, signal_id: Optional[int], decision: dict, setup: dict) -> Optional[int]:
        """Record StockPilot's original decision, then queue the research. Never raises into the engine."""
        s = self.settings()
        if not s.enabled or mode != "paper":
            return None
        try:
            day = decision_time.astimezone(ET).date().isoformat()
            original = dict(decision, symbol=symbol, strategy=strategy, decision_time=to_iso(decision_time),
                            trade_id=trade_id, signal_id=signal_id)
            req = self.db.query_one(
                "SELECT id, status, reached FROM starnet_requests WHERE purpose='candidate' AND session_date=? "
                "AND symbol=? AND NOT (status='failed' AND reached=0) ORDER BY id DESC LIMIT 1", (day, symbol))
            reused, note, req_id = 0, None, None
            if req:
                req_id, reused = int(req["id"]), 1
                note = "same ticker already researched today: this candidate shares that answer (no second charge)"
            else:
                sent_today = int(self.db.scalar(
                    "SELECT COUNT(*) FROM starnet_requests WHERE purpose='candidate' AND session_date=? AND "
                    "NOT (status='failed' AND reached=0)", (day,), 0))
                if sent_today >= s.max_requests_per_day:
                    note = f"not sent: today's StarNet limit ({s.max_requests_per_day} requests) is used up"
            # the original decision is written BEFORE anything is sent
            cid = self.db.insert("starnet_candidates", request_id=req_id, trade_id=trade_id, signal_id=signal_id,
                                 mode=mode, session_date=day, symbol=symbol, strategy=strategy,
                                 decision_time=to_iso(decision_time), original_decision=json.dumps(original),
                                 reused=reused, note=note, created_at=to_iso(self.now()))
            if req_id is None and note is None:
                setup = dict(setup, strategy=strategy, strategy_name=strategy_name)
                req_id = self._create_request("candidate", day, symbol, decision_time, setup, s)
                self.db.update("starnet_candidates", cid, request_id=req_id)
                self._submit(req_id)
            return cid
        except Exception:
            log.exception("StarNet news check: could not record candidate %s", symbol)
            return None

    def resume(self) -> int:
        """After a restart: resend requests that never got a final answer (same key + body => no second charge)."""
        rows = self.db.query("SELECT id FROM starnet_requests WHERE status IN ('queued','sent') ORDER BY id")
        for r in rows:
            self._submit(int(r["id"]))
        return len(rows)

    def pump(self, emit: Callable[..., None]) -> None:
        while True:
            try:
                level, title, message, symbol = self.notes.get_nowait()
            except queue.Empty:
                return
            emit(level, "ai", title, message, symbol)

    def pending(self) -> list[str]:
        with self._lock:
            ids = list(self._inflight)
        if not ids:
            return []
        rows = self.db.query(f"SELECT symbol FROM starnet_requests WHERE id IN ({','.join('?' * len(ids))})", ids)
        return [r["symbol"] for r in rows]

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ test request (settings button)
    def run_test(self, symbol: str, decision_time: datetime) -> dict:
        """A real research request for a ticker the user typed; stored with purpose='test' (never in the stats)."""
        s = self.settings()
        setup = {"strategy": "manual test", "strategy_name": "manual test from settings (no trade)",
                 "reasons": ["connection test requested in StockPilot settings"]}
        day = decision_time.astimezone(ET).date().isoformat()
        rid = self._create_request("test", day, symbol.upper().strip(), decision_time, setup, s)
        self._process(rid)
        return self.db.query_one("SELECT * FROM starnet_requests WHERE id=?", (rid,)) or {}

    # ------------------------------------------------------------------ internals
    def _create_request(self, purpose: str, day: str, symbol: str, decision_time: datetime, setup: dict,
                        s: StarNetSettings) -> int:
        system, user = build_task(symbol, decision_time, setup, s.max_news_age_days)
        body = request_body(s.agent, system, user)
        key = f"stockpilot-newscheck-{uuid.uuid4().hex}"
        return self.db.insert("starnet_requests", purpose=purpose, idempotency_key=key, session_date=day,
                              symbol=symbol, decision_time=to_iso(decision_time), created_at=to_iso(self.now()),
                              agent=s.agent, body=json.dumps(body, sort_keys=True), status="queued")

    def _submit(self, req_id: int) -> None:
        with self._lock:
            if req_id in self._inflight:
                return
            self._inflight.add(req_id)
        self._futures.append(self._pool.submit(self._run, req_id))

    def wait_idle(self, timeout: float = 30.0) -> None:
        """Block until every submitted request finished (tests and the settings test button)."""
        for f in list(self._futures):
            f.result(timeout=timeout)
        self._futures = [f for f in self._futures if not f.done()]

    def _run(self, req_id: int) -> None:
        try:
            self._process(req_id)
        except Exception as exc:  # never let the worker die silently
            log.exception("StarNet news check failed")
            self.db.update("starnet_requests", req_id, status="failed", error_kind="internal", error=str(exc)[:500],
                           verdict="UNKNOWN")
        finally:
            with self._lock:
                self._inflight.discard(req_id)

    def _get_client(self, s: StarNetSettings, key: str) -> StarNetClient:
        sig = (s.address, s.timeout_seconds, key)
        if self._client is None or sig != self._client_sig:
            self._client, self._client_sig = self.client_factory(s, key), sig
        return self._client

    def _cost(self, s: StarNetSettings, pin: int, pout: int) -> Optional[float]:
        if s.cost_mode == "free":
            return 0.0
        if s.cost_mode == "per_token" and (s.input_usd_per_mtok > 0 or s.output_usd_per_mtok > 0):
            return (pin * s.input_usd_per_mtok + pout * s.output_usd_per_mtok) / 1e6
        return None

    def _process(self, req_id: int) -> None:
        row = self.db.query_one("SELECT * FROM starnet_requests WHERE id=?", (req_id,))
        if row is None or row["status"] not in ("queued", "sent"):
            return
        s = self.settings()
        body = json.loads(row["body"])
        decision_time = from_iso(row["decision_time"])
        first_sent = from_iso(row["first_sent_at"])
        attempts = int(row["attempts"] or 0)
        reached = bool(row["reached"])
        key = (self.api_key() or "").strip()
        err: Optional[StarNetError] = None
        for i in range(self.MAX_ATTEMPTS):
            attempts += 1
            t_send = self.now()
            if first_sent is None:
                first_sent = t_send
            self.db.update("starnet_requests", req_id, status="sent", attempts=attempts, first_sent_at=to_iso(first_sent))
            try:
                client = self._get_client(s, key)
                comp = client.complete(body, row["idempotency_key"])
            except StarNetError as e:
                err = e
                reached = reached or e.reached
                self.db.update("starnet_requests", req_id, reached=int(reached))
                # retry only where repeating cannot run the task twice (offline before dispatch, or a keyed replay)
                if e.kind in ("offline", "timeout", "server") and i + 1 < self.MAX_ATTEMPTS:
                    self.sleep(self.RETRY_DELAYS[min(i, len(self.RETRY_DELAYS) - 1)])
                    continue
                break
            received = self.now()
            ep = client._endpoint
            fields: dict[str, Any] = dict(
                status="answered", reached=1, received_at=to_iso(received),
                response_seconds=round((received - first_sent).total_seconds(), 2), starnet_status=comp.status,
                starnet_version=ep.version if ep else "", endpoint=ep.base_url if ep else "",
                prompt_tokens=comp.prompt_tokens, completion_tokens=comp.completion_tokens,
                cost_usd=self._cost(s, comp.prompt_tokens, comp.completion_tokens), run_id=comp.run_id,
                raw=comp.content[:4000])
            try:
                if comp.status != "completed":
                    raise ValueError(f"StarNet run ended '{comp.status}'" + (f": {comp.error}" if comp.error else ""))
                v = validate_answer(parse_answer(comp.content), decision_time, s.max_news_age_days)
                fields.update(verdict=v["verdict"], verdict_raw=v["raw_verdict"], reason=v["reason"],
                              source_url=v["source_url"], source_title=v["source_title"],
                              source_published_at=v["published_at"], validation_note=v["note"])
            except Exception as exc:
                fields.update(verdict="UNKNOWN", verdict_raw="", reason="", validation_note=f"unusable answer: {exc}"[:400])
            self.db.update("starnet_requests", req_id, **fields)
            self.last_error = ""
            verdict = fields["verdict"]
            level = "warning" if verdict == "SKIP" else "info"
            msg = (fields.get("reason") or fields.get("validation_note") or "")[:300]
            self.notes.put((level, f"StarNet news check on {row['symbol']}: {verdict} "
                                   f"({fields['response_seconds']:.0f}s, shadow only)", msg, row["symbol"]))
            return
        assert err is not None
        self.last_error = str(err)
        self.db.update("starnet_requests", req_id, status="failed", verdict="UNKNOWN", error_kind=err.kind,
                       error=str(err)[:500], reached=int(reached))
        why = {"interrupted": "StarNet lost the run before it finished; not re-sent, so it is never paid for twice"}.get(
            err.kind, str(err))
        self.notes.put(("warning", f"StarNet news check on {row['symbol']}: no answer (UNKNOWN)", why[:300],
                        row["symbol"]))


# ---------------------------------------------------------------------------------------------- reporting
def _ensure_schema(db: Database) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA_SQL)


def candidate_rows(db: Database, limit: int = 200) -> list[dict]:
    """One row per candidate, joined with its request and with what StockPilot's own trade did."""
    _ensure_schema(db)
    rows = db.query(
        "SELECT c.*, r.status AS req_status, r.verdict, r.verdict_raw, r.reason, r.source_url, r.source_title, "
        "r.source_published_at, r.validation_note, r.error, r.error_kind, r.received_at, r.response_seconds, "
        "r.first_sent_at, r.prompt_tokens, r.completion_tokens, r.cost_usd, r.reached, "
        "t.status AS trade_status, t.entry_time, t.realized_pnl, t.exit_reason, t.exit_time "
        "FROM starnet_candidates c LEFT JOIN starnet_requests r ON r.id=c.request_id "
        "LEFT JOIN trades t ON t.id=c.trade_id ORDER BY c.id DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        r = dict(r)
        r["timing"], r["late_seconds"] = timing_of(r)
        r["outcome"] = outcome_of(r)
        out.append(r)
    return out


def timing_of(r: dict) -> tuple[str, Optional[float]]:
    """in_time | late | waiting | no_answer | not_sent | not_entered."""
    if r.get("request_id") is None:
        return "not_sent", None
    st = r.get("req_status")
    if st in ("queued", "sent"):
        return "waiting", None
    if st != "answered":
        return "no_answer", None
    received = from_iso(r.get("received_at"))
    entry = from_iso(r.get("entry_time"))
    if entry is None:
        if r.get("trade_status") == "canceled":
            return "not_entered", None
        return "in_time", None   # answered while the entry order was still unfilled
    delta = (received - entry).total_seconds()
    return ("in_time", delta) if delta < 0 else ("late", delta)


def outcome_of(r: dict) -> str:
    ts = r.get("trade_status")
    if ts == "closed":
        return "closed"
    if ts == "canceled":
        return "not_entered"
    return "open"


def _money_block(rows: list[dict]) -> dict:
    closed = [r for r in rows if r["outcome"] == "closed"]
    losers = [float(r["realized_pnl"] or 0) for r in closed if (r["realized_pnl"] or 0) < 0]
    winners = [float(r["realized_pnl"] or 0) for r in closed if (r["realized_pnl"] or 0) > 0]
    avoided, missed = -sum(losers), sum(winners)
    return {"count": len(rows), "closed": len(closed), "stillOpen": sum(1 for r in rows if r["outcome"] == "open"),
            "notEntered": sum(1 for r in rows if r["outcome"] == "not_entered"),
            "losers": len(losers), "winners": len(winners), "lossesAvoided": round(avoided, 4),
            "winsMissed": round(missed, 4), "net": round(avoided - missed, 4)}


def summarize(db: Database) -> dict:
    """The comparison against simply taking every original paper trade."""
    _ensure_schema(db)
    cands = [r for r in candidate_rows(db, limit=100000) if r["mode"] == "paper"]
    reqs = db.query("SELECT * FROM starnet_requests WHERE purpose='candidate'")
    answered = [r for r in cands if r["timing"] in ("in_time", "late")]
    usable = [r for r in answered if r["verdict"] in ("KEEP", "SKIP")]
    in_time = [r for r in answered if r["timing"] == "in_time"]
    late = [r for r in answered if r["timing"] == "late"]
    skip_in_time = [r for r in in_time if r["verdict"] == "SKIP"]
    skip_late = [r for r in late if r["verdict"] == "SKIP"]
    reached = [q for q in reqs if q["reached"]]
    known = [q for q in reached if q["cost_usd"] is not None]
    unknown = [q for q in reached if q["cost_usd"] is None]
    cost_known = round(sum(float(q["cost_usd"]) for q in known), 6)
    tokens = sum(int(q["prompt_tokens"] or 0) + int(q["completion_tokens"] or 0) for q in reqs)
    skip_money = _money_block(skip_in_time)
    timed = len(in_time) + len(late)
    late_share = (len(late) / timed) if timed else None
    times = sorted(float(q["response_seconds"]) for q in reqs if q["response_seconds"] is not None)
    med = times[len(times) // 2] if times else None
    if not cands:
        headline = "no paper buy candidates yet"
    elif late_share is not None and late_share > 0.5:
        headline = (f"most answers arrived late: {len(late)} of {timed} came after the paper entry filled, so "
                    "the research would have to start on the watchlist earlier to matter")
    else:
        headline = f"{sum(1 for r in in_time if r['verdict'] in ('KEEP', 'SKIP'))} of {len(cands)} candidates got a usable answer in time"
    net_after = round(skip_money["net"] - cost_known, 6)
    return {
        "candidates": len(cands),
        "requests": len(reqs), "requestsReached": len(reached),
        "answered": len(answered), "usable": len(usable),
        "usableInTime": sum(1 for r in in_time if r["verdict"] in ("KEEP", "SKIP")),
        "inTime": len(in_time), "late": len(late), "lateShare": late_share,
        "waiting": sum(1 for r in cands if r["timing"] == "waiting"),
        "noAnswer": sum(1 for r in cands if r["timing"] == "no_answer"),
        "notSent": sum(1 for r in cands if r["timing"] == "not_sent"),
        "notEntered": sum(1 for r in cands if r["timing"] == "not_entered"),
        "verdicts": {v: sum(1 for r in answered if r["verdict"] == v) for v in VERDICTS},
        "skipInTime": skip_money,
        "skipLate": _money_block(skip_late),
        "keep": _money_block([r for r in answered if r["verdict"] == "KEEP"]),
        "costKnownUsd": cost_known, "costKnownCount": len(known), "costUnknownCount": len(unknown),
        "tokens": tokens, "medianResponseSeconds": med,
        "netBeforeCost": skip_money["net"], "netAfterKnownCost": net_after,
        "headline": headline,
        "netText": (f"net vs taking every original paper trade: {'+' if net_after >= 0 else '−'}${abs(net_after):.2f}"
                    + (f" (research cost unknown for {len(unknown)} request{'s' if len(unknown) != 1 else ''})"
                       if unknown else "")),
    }


_TIMING_TEXT = {"in_time": "in time", "late": "late", "waiting": "waiting for StarNet", "no_answer": "no answer",
                "not_sent": "not sent", "not_entered": "entry never filled"}


def _et(iso: Optional[str]) -> str:
    dt = from_iso(iso)
    return dt.astimezone(ET).strftime("%b %d %H:%M:%S") if dt else ""


def display_rows(db: Database, limit: int = 100) -> list[dict]:
    """Rows for the AI Activity screen: every candidate, plus test requests from settings (marked as tests)."""
    _ensure_schema(db)
    out = []
    for r in candidate_rows(db, limit):
        pnl = r.get("realized_pnl")
        late = r.get("late_seconds")
        timing = _TIMING_TEXT.get(r["timing"], r["timing"])
        if r["timing"] == "late" and late is not None:
            timing = f"late by {late:.0f}s"
        elif r["timing"] == "in_time" and late is not None:
            timing = f"in time ({-late:.0f}s before the fill)"
        out.append({
            "id": f"c{r['id']}", "test": False, "symbol": r["symbol"], "strategy": r["strategy"],
            "decisionText": _et(r["decision_time"]), "verdict": r.get("verdict") or ("…" if r["timing"] == "waiting" else "UNKNOWN"),
            "rawVerdict": r.get("verdict_raw") or "", "reason": r.get("reason") or "",
            "note": r.get("validation_note") or r.get("error") or r.get("note") or "",
            "sourceUrl": _link(r.get("source_url")), "sourceTitle": _text(r.get("source_title")),
            "sourceTime": _et(r.get("source_published_at")), "responseSeconds": r.get("response_seconds") or -1,
            "timing": r["timing"], "timingText": timing, "outcome": r["outcome"],
            "pnl": float(pnl) if pnl is not None else 0.0, "hasPnl": pnl is not None,
            "reused": bool(r.get("reused")), "tokens": int(r.get("prompt_tokens") or 0) + int(r.get("completion_tokens") or 0),
            "costText": ("$%.4f" % r["cost_usd"]) if r.get("cost_usd") is not None else "cost unknown",
            "sortKey": r["decision_time"]})
    for q in db.query("SELECT * FROM starnet_requests WHERE purpose='test' ORDER BY id DESC LIMIT 20"):
        out.append({
            "id": f"t{q['id']}", "test": True, "symbol": q["symbol"], "strategy": "test request",
            "decisionText": _et(q["decision_time"]), "verdict": q["verdict"] or "…", "rawVerdict": q["verdict_raw"] or "",
            "reason": q["reason"] or "", "note": q["validation_note"] or q["error"] or "",
            "sourceUrl": _link(q["source_url"]), "sourceTitle": _text(q["source_title"]),
            "sourceTime": _et(q["source_published_at"]), "responseSeconds": q["response_seconds"] or -1,
            "timing": "test", "timingText": "test (no trade)", "outcome": "test", "pnl": 0.0, "hasPnl": False,
            "reused": False, "tokens": int(q["prompt_tokens"] or 0) + int(q["completion_tokens"] or 0),
            "costText": ("$%.4f" % q["cost_usd"]) if q["cost_usd"] is not None else "cost unknown",
            "sortKey": q["decision_time"]})
    out.sort(key=lambda x: x["sortKey"] or "", reverse=True)
    return out[:limit]
