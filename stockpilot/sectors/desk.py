"""The premarket sector desk: three research agents, a lead with paper-trading authority, one separate portfolio.

A trading day, in New York time (the exchange calendar decides which days are trading days and when they close):

  08:30  research starts: one request per desk, sent concurrently to three DIFFERENT persistent StarNet agents
         (X-StarNet-Session-Id stockpilot-semis / -banks / -airlines). Each gets premarket prices and its own record.
  09:20  brief deadline. A brief that arrives later is kept and shown as LATE, never used. No brief = MISSING.
  09:30  at the open the lead agent (stockpilot-lead) sees the timely, verified nominations and the live bid/ask,
         and picks up to two names with dollar sizes, or holds cash. No nominations = cash, without a model call.
         When the answer returns, a NEW quote is fetched and the entry is filled against it, never at an earlier
         price; a buy whose ask is above the agent's highest price is not filled.
  close  every position is sold `flatten_minutes_before_close` before the close (early closes included); stops and
         targets are watched in between. After the close the day's result is written and stays on screen.

Restart safety: every StarNet request is stored with its Idempotency-Key and exact body BEFORE it is sent; after a
restart the same key and body are re-sent and StarNet replays the saved answer (no second run, no second charge).
Every portfolio order row is written before the order (simulated or real) and real orders carry deterministic
client_order_ids, so nothing is bought twice. PAPER mode only: the engine never creates this desk in live or demo.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Optional

from ..clock import ET, MarketCalendar, SessionDay
from ..config import AppSettings
from ..data.base import DataUnavailable
from ..models import Quote
from ..risk.fees import CostModel
from ..starnet.client import StarNetClient, StarNetError
from ..storage.db import Database, from_iso, to_iso
from . import prompts
from .coverage import ALL_SYMBOLS, DESK_BY_ID, DESKS, LEAD_SESSION_ID, Desk, desk_of
from .fills import FillResult, QuoteFills

log = logging.getLogger(__name__)
EPS = 1e-9

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sector_days(
  day TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  research_at TEXT, deadline_at TEXT, open_at TEXT, close_at TEXT, flatten_at TEXT,
  early_close INTEGER NOT NULL DEFAULT 0,
  research_started_at TEXT,
  research_note TEXT,
  briefs_closed_at TEXT,
  lead_status TEXT,
  lead_note TEXT,
  lead_quotes TEXT,
  decision_json TEXT,
  decided_at TEXT,
  decision_quotes TEXT, decision_quotes_at TEXT,
  exit_quotes TEXT, exit_quotes_at TEXT,
  fills_kind TEXT, fills_label TEXT, fills_account TEXT,
  lead_by_at TEXT, lead_received_at TEXT,
  capital_start REAL,
  status TEXT NOT NULL,
  finalized_at TEXT,
  result_json TEXT
);
CREATE TABLE IF NOT EXISTS sector_requests(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL,
  role TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  session_id TEXT NOT NULL,
  agent TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  reached INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  first_sent_at TEXT, received_at TEXT, response_seconds REAL,
  starnet_status TEXT, starnet_version TEXT, endpoint TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL, run_id TEXT,
  raw TEXT, error_kind TEXT, error TEXT,
  UNIQUE(day, role)
);
CREATE TABLE IF NOT EXISTS sector_briefs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL,
  desk TEXT NOT NULL,
  request_id INTEGER,
  state TEXT NOT NULL,
  on_time INTEGER,
  missing_at_cutoff INTEGER NOT NULL DEFAULT 0,
  valid INTEGER,
  decision TEXT, symbol TEXT,
  what_changed TEXT, scope TEXT, affected TEXT,
  source_url TEXT, source_title TEXT, source_published_at TEXT,
  already_moved TEXT, why_remains TEXT,
  max_entry_price REAL, stop_loss_pct REAL, confidence REAL, peer_read TEXT,
  validation_note TEXT,
  received_at TEXT,
  premarket_start TEXT, premarket_cutoff TEXT,
  lead_choice TEXT, lead_reason TEXT,
  shadow_entry REAL, shadow_exit REAL, shadow_pct REAL, basket_pct REAL,
  UNIQUE(day, desk)
);
CREATE TABLE IF NOT EXISTS sector_positions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL,
  desk TEXT NOT NULL,
  symbol TEXT NOT NULL,
  status TEXT NOT NULL,
  fills_kind TEXT NOT NULL,
  fills_account TEXT,
  planned_dollars REAL, max_entry_price REAL, stop_pct REAL, target_pct REAL,
  lead_reason TEXT,
  size_note TEXT,
  entry_client_id TEXT NOT NULL UNIQUE,
  entry_attempts INTEGER NOT NULL DEFAULT 0,
  entry_order_id TEXT, qty REAL, entry_price REAL, entry_time TEXT,
  entry_bid REAL, entry_ask REAL, entry_quote_time TEXT,
  stop_price REAL, target_price REAL,
  exit_client_id TEXT, exit_order_id TEXT, exit_price REAL, exit_time TEXT, exit_reason TEXT,
  exit_bid REAL, exit_ask REAL, exit_quote_time TEXT,
  exit_qty REAL NOT NULL DEFAULT 0, exit_value REAL NOT NULL DEFAULT 0, exit_attempts INTEGER NOT NULL DEFAULT 0,
  fees REAL NOT NULL DEFAULT 0, spread_cost REAL NOT NULL DEFAULT 0, realized_pnl REAL,
  note TEXT,
  UNIQUE(day, symbol)
);
"""

ROLES = tuple(d.id for d in DESKS)


# columns added after 1.4.0: a 1.4.0 database gets them in place (existing rows keep their values)
ADDED_COLUMNS = {
    "sector_days": [("fills_account", "TEXT"), ("lead_by_at", "TEXT"), ("lead_received_at", "TEXT")],
    "sector_positions": [("fills_account", "TEXT"), ("exit_quote_time", "TEXT"),
                         ("exit_qty", "REAL NOT NULL DEFAULT 0"), ("exit_value", "REAL NOT NULL DEFAULT 0"),
                         ("exit_attempts", "INTEGER NOT NULL DEFAULT 0")],
}


def ensure_schema(db: Database) -> None:
    with db._lock:
        db._conn.executescript(SCHEMA_SQL)
        for table, cols in ADDED_COLUMNS.items():
            have = {r[1] for r in db._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, decl in cols:
                if name not in have:
                    db._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        db._conn.commit()


def _at(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.strip().split(":"))
    return datetime.combine(day, time(h, m), tzinfo=ET)


def quote_problem(q: Optional[Quote], now: datetime, max_age_s: float) -> str:
    """Why a quote can't be used to fill or to price a comparison ("" = usable): no two-sided quote, or too old."""
    if q is None or q.bid <= 0 or q.ask <= 0 or q.ask < q.bid:
        return "no live bid/ask"
    if q.timestamp is None:
        return "the quote has no time"
    age = (now - q.timestamp).total_seconds()
    if age > max_age_s:
        return f"the quote is {age:.0f}s old (your limit is {max_age_s:.0f}s)"
    return ""


def _quote_row(symbol: str, snap, now: Optional[datetime] = None, max_age_s: Optional[float] = None) -> dict:
    if snap is None:
        return {"symbol": symbol, "price": None, "fresh": False}
    q = snap.quote
    mv = (snap.price / snap.prev_close - 1) * 100 if snap.prev_close else None
    row = {"symbol": symbol, "price": float(snap.price), "prev_close": float(snap.prev_close or 0),
           "move_pct": mv, "time": to_iso(snap.timestamp),
           "time_et": snap.timestamp.astimezone(ET).strftime("%H:%M") if snap.timestamp else "",
           "bid": float(q.bid) if q else None, "ask": float(q.ask) if q else None,
           "spread_bps": float(q.spread_bps) if q and q.spread_bps != float("inf") else None,
           "quote_time": to_iso(q.timestamp) if q else None}
    if now is not None and max_age_s is not None:
        why = quote_problem(q, now, max_age_s)
        row["fresh"] = not why
        row["quote_age_s"] = round((now - q.timestamp).total_seconds(), 1) if q and q.timestamp else None
        if why:
            row["stale_note"] = why
    return row


def _account(f) -> str:
    """Which account a fill method trades: "simulated", or the Alpaca paper account number."""
    return str(getattr(f, "account", "") or ("simulated" if f.kind == "simulated" else ""))


def _usable(row: Optional[dict]) -> bool:
    """A recorded quote row counts for a comparison only if it was fresh when recorded (1.4.0 rows: no flag)."""
    return bool(row) and row.get("fresh", True) is not False


class SectorDesk:
    WORKERS = 4
    MAX_ATTEMPTS = 6
    RETRY_DELAYS = (5.0, 15.0, 30.0, 60.0, 60.0)
    QUOTE_SECONDS = 5.0
    ENTRY_RETRY_SECONDS = 15.0
    ENTRY_WINDOW_AFTER_LEAD_MIN = 10
    REAL_ORDER_TIMEOUT_S = 60.0
    FILLS_RETRY_SECONDS = 60.0

    def __init__(self, db: Database, settings: Callable[[], AppSettings], now: Callable[[], datetime],
                 calendar: MarketCalendar, data, *, mode: str,
                 api_key: Callable[[], Optional[str]] = lambda: None,
                 client_factory: Optional[Callable[[AppSettings, str], StarNetClient]] = None,
                 fills_factory: Optional[Callable[[], Any]] = None,
                 costs: Optional[CostModel] = None,
                 sleep: Callable[[float], None] = lambda s: threading.Event().wait(s),
                 scanner_pnl: Optional[Callable[[str], dict]] = None):
        if mode != "paper":
            raise ValueError("the sector desk trades paper money only")
        self.db, self.settings, self.now, self.calendar, self.data = db, settings, now, calendar, data
        self.api_key = api_key
        self.client_factory = client_factory or (lambda s, k: StarNetClient(s.starnet.address, k,
                                                                             timeout_s=s.starnet.timeout_seconds))
        self.fills_factory = fills_factory or (lambda: QuoteFills(now))
        self._fills_by: dict[tuple[str, str], Any] = {}       # (kind, account) -> the object that fills it
        self._fills_tried: dict[tuple[str, str], datetime] = {}
        self._waiting_warned: set[int] = set()
        self.costs = costs or CostModel()
        self.sleep = sleep
        self.scanner_pnl = scanner_pnl
        self.notes: "queue.Queue[tuple]" = queue.Queue()
        self._pool = ThreadPoolExecutor(max_workers=self.WORKERS, thread_name_prefix="sector-desk")
        self._inflight: set[int] = set()
        self._futures: list = []
        self._lock = threading.Lock()
        self._clients: dict[tuple, StarNetClient] = {}
        self._last_quotes_at: Optional[datetime] = None
        self._last_entry_try: dict[int, datetime] = {}
        self._real_pending_since: dict[str, datetime] = {}
        self.last_error = ""
        ensure_schema(db)

    # ================================================================== engine-thread API
    def resume(self) -> int:
        """After a restart: re-send requests that never got a final answer (same key + body: StarNet replays)."""
        rows = self.db.query("SELECT id FROM sector_requests WHERE status IN ('queued','sent') ORDER BY id")
        for r in rows:
            self._submit(int(r["id"]))
        if rows:
            self._note("info", "sector agents: re-sending unanswered requests",
                       f"{len(rows)} request(s) were waiting when StockPilot stopped; StarNet replays saved answers, "
                       "so nothing is run or paid for twice")
        return len(rows)

    def pump(self, emit: Callable[..., None]) -> None:
        while True:
            try:
                level, title, message, symbol, notify = self.notes.get_nowait()
            except queue.Empty:
                return
            emit(level, "ai", title, message, symbol, notify=notify)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def wait_idle(self, timeout: float = 30.0) -> None:
        for f in list(self._futures):
            f.result(timeout=timeout)
        self._futures = [f for f in self._futures if not f.done()]

    def busy(self) -> list[str]:
        with self._lock:
            ids = list(self._inflight)
        if not ids:
            return []
        return [r["role"] for r in self.db.query(
            f"SELECT role FROM sector_requests WHERE id IN ({','.join('?' * len(ids))})", ids)]

    def tick(self, now: datetime) -> None:
        """Called on every engine step (every ~2 s, also before the open). Never raises into the engine."""
        try:
            self._tick(now)
        except Exception as exc:
            log.exception("sector desk tick failed")
            self.last_error = str(exc)[:300]

    # ================================================================== the day's schedule
    def _tick(self, now: datetime) -> None:
        s = self.settings()
        sec = s.sectors
        open_pos = self.db.query("SELECT * FROM sector_positions WHERE status IN ('pending_entry','open','pending_exit')")
        today = now.astimezone(ET).date()
        sess = self.calendar.session(today)
        if not sec.enabled and not open_pos:
            return
        # positions from an earlier day (the app was not running at that day's close-out) are closed first
        for p in open_pos:
            if p["day"] != today.isoformat():
                self._manage_day(now, date.fromisoformat(p["day"]), None, s)
        if sess is None:
            return
        day = sess.day.isoformat()
        row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        if row is None:
            if not sec.enabled:
                return
            research_at = _at(sess.day, sec.research_time_et)
            if now < research_at or now >= sess.close:
                return
            row = self._start_day(now, sess, s)
        if row["status"] == "closed":
            return
        self._manage_day(now, sess.day, sess, s)

    def _times(self, sess: SessionDay, s: AppSettings) -> dict:
        sec, r = s.sectors, s.risk
        return {"research": _at(sess.day, sec.research_time_et), "deadline": _at(sess.day, sec.brief_deadline_et),
                "open": sess.open, "close": sess.close,
                "lead_by": sess.open + timedelta(minutes=sec.lead_window_minutes),
                "entry_by": sess.open + timedelta(minutes=sec.lead_window_minutes + self.ENTRY_WINDOW_AFTER_LEAD_MIN),
                "flatten": sess.close - timedelta(minutes=r.flatten_minutes_before_close)}

    def _start_day(self, now: datetime, sess: SessionDay, s: AppSettings) -> dict:
        t = self._times(sess, s)
        day = sess.day.isoformat()
        late_start = now >= t["deadline"]
        note = ""
        if late_start:
            note = (f"StockPilot wasn't running between {t['research']:%H:%M} and {t['deadline']:%H:%M} New York "
                    f"time (it started {now.astimezone(ET):%H:%M}), so no research was done today")
        elif now - t["research"] > timedelta(minutes=2):
            note = (f"research started late, at {now.astimezone(ET):%H:%M} New York time, because StockPilot wasn't "
                    f"running at {t['research']:%H:%M}")
        self.db.execute(
            "INSERT OR IGNORE INTO sector_days(day, created_at, research_at, deadline_at, open_at, close_at, flatten_at, "
            "early_close, research_started_at, research_note, status, capital_start) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (day, to_iso(now), to_iso(t["research"]), to_iso(t["deadline"]), to_iso(sess.open), to_iso(sess.close),
             to_iso(t["flatten"]), int(sess.early_close), None if late_start else to_iso(now), note,
             "missed" if late_start else "researching", self.equity()))
        if late_start:
            for d in DESKS:
                self.db.execute("INSERT OR IGNORE INTO sector_briefs(day, desk, state, missing_at_cutoff, validation_note) "
                                "VALUES(?,?,?,?,?)", (day, d.id, "missing", 1, note))
            self._note("warning", "sector agents: no research today", note, None, True)
        else:
            self._launch_research(now, sess, s, t)
        return self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,)) or {}

    def _launch_research(self, now: datetime, sess: SessionDay, s: AppSettings, t: dict) -> None:
        day = sess.day.isoformat()
        try:
            snaps = self.data.get_snapshots(ALL_SYMBOLS + [d.context_etf for d in DESKS])
        except DataUnavailable as exc:
            log.warning("sector desk: no premarket prices: %s", exc)
            snaps = {}
        ids = []
        for d in DESKS:
            rows = [_quote_row(sym, snaps.get(sym)) for sym in d.symbols + [d.context_etf]]
            user = prompts.brief_user(d, now, t["deadline"], sess.open, rows, self.history_lines(d.id, day),
                                      sess.close if sess.early_close else None)
            agent = getattr(s.sectors, f"{d.id}_agent", "") or s.starnet.agent
            body = prompts.research_body(agent, prompts.brief_system(d), user)
            rid = self._create_request(day, d.id, d.session_id, agent, body, now)
            self.db.execute("INSERT OR IGNORE INTO sector_briefs(day, desk, request_id, state, premarket_start) "
                            "VALUES(?,?,?,?,?)", (day, d.id, rid, "researching", json.dumps(rows)))
            ids.append(rid)
        for rid in ids:           # all three go out at once, to three different StarNet agents
            self._submit(rid)
        self._note("info", "sector agents started their morning research",
                   f"semiconductors, banks and airlines are researching on three StarNet agents; briefs are due by "
                   f"{t['deadline'].astimezone(ET):%H:%M} New York time", None, True)

    def _manage_day(self, now: datetime, d: date, sess: Optional[SessionDay], s: AppSettings) -> None:
        day = d.isoformat()
        row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        if row is None:
            return
        if sess is None:
            sess = self.calendar.session(d)
        t = self._times(sess, s)
        # 1. brief cutoff
        if row["briefs_closed_at"] is None and now >= t["deadline"]:
            self._close_briefs(now, day)
        # 2. the opening decision
        if row["lead_status"] is None and now >= t["open"] and row["status"] != "closed":
            self._open_decision(now, day, t, s)
            row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        lead_by = from_iso(row["lead_by_at"]) or t["lead_by"]
        if row["lead_status"] == "sent" and now > lead_by:
            self.db.execute("UPDATE sector_days SET lead_status='late', lead_note=? WHERE day=? AND lead_status='sent'",
                            (f"the lead didn't answer by {lead_by.astimezone(ET):%H:%M}; the portfolio stays in cash",
                             day))
            self._record_decision_quotes(now, day)
            self._note("warning", "sector lead: no decision in time", "the portfolio holds cash today", None, True)
        if row["lead_status"] in ("failed", "late") and not row["decision_quotes"]:
            self._record_decision_quotes(now, day)
        if row["lead_status"] in ("answered", "executing"):
            self._execute(now, day, t, s)
        # 3. entries waiting for a better price, open positions, the close-out
        self._manage_positions(now, day, t, s)
        # 4. after the close: the day's result
        row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        if row["status"] != "closed" and now >= t["close"]:
            busy = self.db.scalar("SELECT COUNT(*) FROM sector_positions WHERE day=? AND status IN "
                                  "('pending_entry','open','pending_exit')", (day,), 0)
            if not busy:
                self._finalize(now, day, t, s)

    def _close_briefs(self, now: datetime, day: str) -> None:
        try:
            snaps = self.data.get_snapshots(ALL_SYMBOLS)
        except DataUnavailable:
            snaps = {}
        for b in self.db.query("SELECT * FROM sector_briefs WHERE day=?", (day,)):
            desk = DESK_BY_ID[b["desk"]]
            rows = [_quote_row(sym, snaps.get(sym)) for sym in desk.symbols]
            fields = {"premarket_cutoff": json.dumps(rows)}
            if b["state"] == "researching":
                fields["missing_at_cutoff"] = 1
            self.db.update("sector_briefs", b["id"], **fields)
        self.db.execute("UPDATE sector_days SET briefs_closed_at=?, status=CASE WHEN status='researching' "
                        "THEN 'briefs_closed' ELSE status END WHERE day=?", (to_iso(now), day))
        briefs = self.db.query("SELECT * FROM sector_briefs WHERE day=?", (day,))
        picks = [b["symbol"] for b in briefs if b["on_time"] and b["valid"] and b["decision"] == "PICK"]
        missing = [DESK_BY_ID[b["desk"]].name for b in briefs if b["state"] in ("researching", "failed", "missing")]
        msg = (f"nominated: {', '.join(picks) if picks else 'nothing'}"
               + (f" · missing: {', '.join(missing)}" if missing else ""))
        self._note("info", "sector briefs are in" if not missing else "sector briefs: deadline passed", msg, None, True)

    def nominations(self, day: str) -> list[dict]:
        rows = self.db.query("SELECT * FROM sector_briefs WHERE day=? AND on_time=1 AND valid=1 AND decision='PICK' "
                             "ORDER BY id", (day,))
        return rows

    def _open_decision(self, now: datetime, day: str, t: dict, s: AppSettings) -> None:
        sec = s.sectors
        if now > t["lead_by"]:
            self.db.execute("UPDATE sector_days SET lead_status='skipped', lead_note=?, status='decided' WHERE day=?",
                            (f"StockPilot wasn't running at the open (it started {now.astimezone(ET):%H:%M}); "
                             "no decision was made and the portfolio stayed in cash", day))
            for b in self.db.query("SELECT id, state FROM sector_briefs WHERE day=?", (day,)):
                if b["state"] == "researching":
                    self.db.update("sector_briefs", b["id"], missing_at_cutoff=1)
            return
        noms = self.nominations(day)
        for b in self.db.query("SELECT id, state FROM sector_briefs WHERE day=?", (day,)):
            if b["state"] == "researching":
                self.db.update("sector_briefs", b["id"], missing_at_cutoff=1)
        try:
            snaps = self.data.get_snapshots(ALL_SYMBOLS)
        except DataUnavailable as exc:
            snaps = {}
            log.warning("sector desk: no quotes at the open: %s", exc)
        quotes = {sym: _quote_row(sym, snaps.get(sym), now, s.risk.max_data_age_seconds) for sym in ALL_SYMBOLS}
        fills = self._default_fills()   # decided once, at the open; every position keeps it until it is sold
        self.db.execute("UPDATE sector_days SET lead_quotes=?, fills_kind=?, fills_label=?, fills_account=? WHERE day=?",
                        (json.dumps(quotes), fills.kind, fills.label, _account(fills), day))
        if not noms:
            self.db.execute("UPDATE sector_days SET lead_status='no_nominations', decided_at=?, status='decided', "
                            "lead_note=?, decision_json=? WHERE day=?",
                            (to_iso(now), "no timely, verified nomination: cash, without asking the lead (no charge)",
                             json.dumps({"decision": "CASH", "buys": [], "passed": [], "summary": "no nominations"}), day))
            self._record_decision_quotes(now, day, snaps)
            self._note("info", "sector desk holds cash today", "no timely, verified nomination arrived", None, True)
            return
        lim = self.limits(s)
        items = []
        for b in noms:
            q = quotes.get(b["symbol"]) or {}
            items.append(dict(b, desk_name=DESK_BY_ID[b["desk"]].name, quote=q, prev_close=q.get("prev_close"),
                              move_now_pct=q.get("move_pct"), affected=json.loads(b["affected"] or "[]")))
        records = {d.id: self.record_line(d.id, day) for d in DESKS}
        user = prompts.lead_user(now, items, lim, records)
        agent = sec.lead_agent or s.starnet.agent
        body = prompts.lead_body(agent, lim["max_names"], user)
        rid = self._create_request(day, "lead", LEAD_SESSION_ID, agent, body, now)
        self.db.execute("UPDATE sector_days SET lead_status='sent', status='deciding', lead_by_at=? WHERE day=?",
                        (to_iso(t["lead_by"]), day))
        self._submit(rid)
        self._note("info", "sector lead is deciding", f"nominations: {', '.join(b['symbol'] for b in noms)}", None, False)

    # ================================================================== how orders are filled
    def _remember(self, f) -> None:
        self._fills_by[(f.kind, _account(f))] = f

    def _default_fills(self):
        """How today's NEW positions are filled. A separate paper account may have been added or removed since
        yesterday, so this is asked once a day, at the open."""
        f = self.fills_factory()
        self._remember(f)
        return f

    def _fills_for(self, kind: Optional[str], account: Optional[str], now: Optional[datetime] = None):
        """The fill method AND account a position was opened with, never another one. None while that one isn't
        available (the separate paper account's keys were removed or replaced, or it doesn't answer): the position
        then waits, instead of being sold on a different account or at a simulated price."""
        kind = kind or "simulated"
        if kind == "simulated":
            for (k, _a), f in self._fills_by.items():
                if k == "simulated":
                    return f
            f = QuoteFills(self.now)
            self._remember(f)
            return f
        account = account or ""          # "" only for positions written by 1.4.0, which didn't record the account
        for (k, a), f in self._fills_by.items():
            if k == kind and (a == account or not account):
                return f
        now = now or self.now()
        last = self._fills_tried.get((kind, account))
        if last is not None and (now - last).total_seconds() < self.FILLS_RETRY_SECONDS:
            return None
        self._fills_tried[(kind, account)] = now
        try:
            f = self.fills_factory()
        except Exception as exc:
            log.warning("sector desk: fill method unavailable: %s", exc)
            return None
        self._remember(f)
        if f.kind == kind and (_account(f) == account or not account):
            return f
        return None

    def _position_fills(self, now: datetime, p: dict):
        f = self._fills_for(p["fills_kind"], p["fills_account"], now)
        if f is None:
            where = (f"the Alpaca paper account {p['fills_account']}" if p["fills_account"]
                     else "its separate Alpaca paper account")
            note = (f"waiting: this position was opened on {where}, which isn't available right now (keys removed or "
                    "replaced, or the account didn't answer). It is only ever traded there.")
            if (p["note"] or "") != note:
                self.db.update("sector_positions", p["id"], note=note)
            if p["id"] not in self._waiting_warned:
                self._waiting_warned.add(p["id"])
                self._note("warning", f"sector desk: {p['symbol']} is waiting for its paper account", note,
                           p["symbol"], True)
        return f

    # ================================================================== portfolio
    def equity(self) -> float:
        start = self.settings().sectors.starting_capital
        # realized_pnl is also kept for a position that is partly sold, so cash and equity see the sold part
        return start + float(self.db.scalar("SELECT SUM(realized_pnl) FROM sector_positions "
                                            "WHERE realized_pnl IS NOT NULL", (), 0.0))

    def cash(self) -> float:
        held = float(self.db.scalar("SELECT SUM((COALESCE(qty,0)-COALESCE(exit_qty,0))*COALESCE(entry_price,0)) "
                                    "FROM sector_positions "
                                    "WHERE status IN ('open','pending_exit')", (), 0.0))
        reserved = float(self.db.scalar("SELECT SUM(planned_dollars) FROM sector_positions WHERE status='pending_entry'",
                                        (), 0.0))
        return max(0.0, self.equity() - held - reserved)

    def limits(self, s: AppSettings) -> dict:
        r = s.risk
        eq = self.equity()
        scale = eq / r.starting_capital if s.compounding.mode == "reinvest" else s.sectors.starting_capital / r.starting_capital
        return {"cash": self.cash(), "equity": eq, "max_names": min(s.sectors.max_names, r.max_positions),
                "max_position": r.max_position_usd * scale, "min_order": r.min_order_usd,
                "max_risk": eq * r.max_risk_per_trade_pct / 100, "min_stop": r.min_stop_pct, "max_stop": r.max_stop_pct,
                "default_stop": r.default_stop_pct}

    def _record_decision_quotes(self, now: datetime, day: str, snaps: Optional[dict] = None) -> None:
        if self.db.scalar("SELECT decision_quotes FROM sector_days WHERE day=?", (day,)):
            return
        if snaps is None:
            try:
                snaps = self.data.get_snapshots(ALL_SYMBOLS)
            except DataUnavailable:
                return
        q = {sym: _quote_row(sym, snaps.get(sym), now, self.settings().risk.max_data_age_seconds) for sym in ALL_SYMBOLS}
        self.db.execute("UPDATE sector_days SET decision_quotes=?, decision_quotes_at=? WHERE day=?",
                        (json.dumps(q), to_iso(now), day))

    def _execute(self, now: datetime, day: str, t: dict, s: AppSettings) -> None:
        """Runs once the lead's answer is back. The fresh quotes fetched HERE are the decision-time prices."""
        row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        lead_by = from_iso(row["lead_by_at"]) or t["lead_by"]
        decided = from_iso(row["decided_at"])
        if row["lead_status"] == "answered" and (decided is None or decided > lead_by):
            # an answer recorded after the deadline (e.g. by 1.4.0) is never traded
            self._lead_too_late(day, decided or now, lead_by)
            return
        dec = json.loads(row["decision_json"] or "{}")
        self.db.execute("UPDATE sector_days SET lead_status='executing' WHERE day=?", (day,))
        try:
            snaps = self.data.get_snapshots(ALL_SYMBOLS)
        except DataUnavailable:
            snaps = None
        if snaps is not None:
            self._record_decision_quotes(now, day, snaps)
        lim = self.limits(s)
        kind, account = row["fills_kind"] or "simulated", row["fills_account"]
        chosen = {b["symbol"] for b in dec.get("buys", [])}
        passed = {p["symbol"]: p["reason"] for p in dec.get("passed", [])}
        for b in self.nominations(day):
            if b["symbol"] in chosen:
                reason = next(x["reason"] for x in dec["buys"] if x["symbol"] == b["symbol"])
                self.db.update("sector_briefs", b["id"], lead_choice="bought", lead_reason=reason)
            else:
                self.db.update("sector_briefs", b["id"], lead_choice="passed",
                               lead_reason=passed.get(b["symbol"]) or "not chosen (the lead gave no reason)")
        cash_left = lim["cash"]
        for buy in dec.get("buys", []):
            sym = buy["symbol"]
            if self.db.query_one("SELECT id FROM sector_positions WHERE day=? AND symbol=?", (day, sym)):
                continue  # restart: this buy was already written
            brief = self.db.query_one("SELECT * FROM sector_briefs WHERE day=? AND symbol=? AND on_time=1 AND valid=1",
                                      (day, sym))
            stop = buy.get("stop_loss_pct") or (brief or {}).get("stop_loss_pct") or lim["default_stop"]
            stop = min(max(float(stop), lim["min_stop"]), lim["max_stop"])
            target = buy.get("target_pct") or 2 * stop
            target = min(max(float(target), 0.2), 20.0)
            asked = buy.get("dollars") or lim["max_position"]
            dollars = min(asked, lim["max_position"], cash_left, lim["max_risk"] / (stop / 100))
            note = ""
            if dollars + EPS < asked:
                note = f"sized down from ${asked:.2f} to ${dollars:.2f} by your limits"
            status = "pending_entry"
            if dollars < lim["min_order"]:
                status, note = "not_filled", f"${dollars:.2f} is below the minimum order (${lim['min_order']:.2f})"
            cash_left -= max(0.0, dollars) if status == "pending_entry" else 0.0
            tag = day.replace("-", "")
            self.db.insert("sector_positions", day=day, desk=(desk_of(sym) or DESKS[0]).id, symbol=sym, status=status,
                           fills_kind=kind, fills_account=account, planned_dollars=round(dollars, 2),
                           max_entry_price=(brief or {}).get("max_entry_price"), stop_pct=stop, target_pct=target,
                           lead_reason=buy.get("reason"), entry_client_id=f"sp-sector-{tag}-{sym}-in",
                           size_note=note, note=note if status == "not_filled" else "")
        self.db.execute("UPDATE sector_days SET lead_status='executed', status='trading' WHERE day=?", (day,))
        pend = self.db.query("SELECT * FROM sector_positions WHERE day=? AND status='pending_entry'", (day,))
        for p in pend:
            self._try_entry(now, p, t, s, snaps)
        buys = ", ".join(f"{b['symbol']} ${b['dollars']:.0f}" for b in dec.get("buys", [])) or "cash"
        self._note("info", f"sector lead decided: {buys}", dec.get("summary") or "", None, True)

    def _try_entry(self, now: datetime, p: dict, t: dict, s: AppSettings, snaps: Optional[dict] = None) -> None:
        if p["entry_order_id"] and p["fills_kind"] != "simulated":
            self._poll_real_entry(now, p, t)
            return
        if now > t["entry_by"] or now >= t["flatten"]:
            self.db.update("sector_positions", p["id"], status="not_filled",
                           note=(p["note"] or "") + f"{' · ' if p['note'] else ''}no acceptable price by "
                                f"{t['entry_by'].astimezone(ET):%H:%M}")
            self._note("warning", f"sector desk: {p['symbol']} not bought", "price never came back under the "
                       "agent's highest price (or the spread stayed too wide)", p["symbol"], True)
            return
        if snaps is None or p["symbol"] not in (snaps or {}):
            try:
                snaps = self.data.get_snapshots([p["symbol"]])
            except DataUnavailable as exc:
                self.db.update("sector_positions", p["id"], note=f"no quote: {exc}"[:300])
                return
        fills = self._position_fills(now, p)
        if fills is None:
            self._last_entry_try[p["id"]] = now
            return
        snap = snaps.get(p["symbol"])
        q = snap.quote if snap is not None else None
        attempts = int(p["entry_attempts"] or 0) + 1
        self._last_entry_try[p["id"]] = now
        r = s.risk
        why = quote_problem(q, now, r.max_data_age_seconds)   # never fill at an old or one-sided quote
        if why:
            pass
        elif p["max_entry_price"] and q.ask > p["max_entry_price"] + EPS:
            why = f"ask ${q.ask:.2f} is above the agent's highest price ${p['max_entry_price']:.2f}"
        elif q.spread_bps > r.max_spread_bps:
            why = f"spread {q.spread_bps:.0f} bps is wider than your {r.max_spread_bps:.0f} bps limit"
        elif not (r.min_price <= q.ask <= r.max_price):
            why = f"price ${q.ask:.2f} is outside your price limits"
        if why:
            self.db.update("sector_positions", p["id"], entry_attempts=attempts, note=f"waiting: {why}")
            return
        qty = round(p["planned_dollars"] / q.ask, 6)
        limit = min(p["max_entry_price"] or q.ask * 1.002, q.ask * 1.002)
        self.db.update("sector_positions", p["id"], entry_attempts=attempts, entry_bid=q.bid, entry_ask=q.ask,
                       entry_quote_time=to_iso(q.timestamp))
        res = fills.buy(p["entry_client_id"], p["symbol"], qty, limit, q)
        self._apply_entry(now, p, res, q, fills.label)

    def _apply_entry(self, now: datetime, p: dict, res: FillResult, q: Optional[Quote], label: str = "") -> None:
        if res.status == "pending":
            self.db.update("sector_positions", p["id"], entry_order_id=res.order_id or p["entry_order_id"],
                           note=f"order sent ({res.note})")
            self._real_pending_since.setdefault(p["entry_client_id"], now)
            return
        if res.status != "filled" or res.qty <= 0:
            self.db.update("sector_positions", p["id"], note=f"not filled: {res.note}")
            return
        mid = q.mid if q is not None else res.price
        spread = max(0.0, res.price - mid) * res.qty
        fees = self.costs.buy_fees(res.qty)
        stop_px = res.price * (1 - p["stop_pct"] / 100)
        tgt_px = res.price * (1 + p["target_pct"] / 100)
        self.db.update("sector_positions", p["id"], status="open", qty=res.qty, entry_price=res.price,
                       entry_time=to_iso(res.time or now), entry_order_id=res.order_id or None,
                       stop_price=stop_px, target_price=tgt_px, fees=fees, spread_cost=spread,
                       note=res.note)
        self._note("success", f"sector desk bought {p['symbol']}",
                   f"{res.qty:.4f} sh at ${res.price:.2f} ({label or p['fills_kind']}) · stop ${stop_px:.2f} · "
                   f"target ${tgt_px:.2f}", p["symbol"], True)

    def _poll_real_entry(self, now: datetime, p: dict, t: dict) -> None:
        fills = self._position_fills(now, p)
        if fills is None:
            return
        res = fills.poll(p["entry_client_id"])
        if res.status == "pending":
            since = self._real_pending_since.setdefault(p["entry_client_id"], now)
            if (now - since).total_seconds() > self.REAL_ORDER_TIMEOUT_S:
                try:
                    fills.cancel(p["entry_client_id"])
                except Exception as exc:
                    log.warning("cancel failed: %s", exc)
            return
        if res.status == "filled":
            self._apply_entry(now, p, res, Quote(p["entry_bid"] or res.price, p["entry_ask"] or res.price, 0, 0, now),
                              fills.label)
        else:
            self.db.update("sector_positions", p["id"], status="not_filled", note=f"order {res.note}")

    def _manage_positions(self, now: datetime, day: str, t: dict, s: AppSettings) -> None:
        rows = self.db.query("SELECT * FROM sector_positions WHERE day=? AND status IN "
                             "('pending_entry','open','pending_exit')", (day,))
        if not rows:
            if now >= t["flatten"]:
                self._record_exit_quotes(now, day, t)
            return
        for p in rows:
            if p["status"] == "pending_entry":
                last = self._last_entry_try.get(p["id"])
                if p["entry_order_id"] and p["fills_kind"] != "simulated":
                    self._poll_real_entry(now, p, t)
                elif last is None or (now - last).total_seconds() >= self.ENTRY_RETRY_SECONDS:
                    self._try_entry(now, p, t, s)
            elif p["status"] == "pending_exit":
                self._poll_real_exit(now, p)
        held = [p for p in rows if p["status"] == "open"]
        if not held:
            if now >= t["flatten"]:
                self._record_exit_quotes(now, day, t)
            return
        flatten = now >= t["flatten"]
        if not flatten and self._last_quotes_at and (now - self._last_quotes_at).total_seconds() < self.QUOTE_SECONDS:
            return
        self._last_quotes_at = now
        try:
            snaps = self.data.get_snapshots(sorted({p["symbol"] for p in held} | (set(ALL_SYMBOLS) if flatten else set())))
        except DataUnavailable as exc:
            log.warning("sector desk: quotes unavailable: %s", exc)
            return
        if flatten:
            self._record_exit_quotes(now, day, t, snaps)
        max_age = s.risk.max_data_age_seconds
        unreal = 0.0
        for p in held:
            snap = snaps.get(p["symbol"])
            if snap is not None and not quote_problem(snap.quote, now, max_age):
                unreal += (snap.quote.bid - p["entry_price"]) * (p["qty"] - (p["exit_qty"] or 0))
        realized = float(self.db.scalar("SELECT SUM(realized_pnl) FROM sector_positions WHERE day=? AND "
                                        "realized_pnl IS NOT NULL", (day,), 0.0))
        loss_hit = realized + unreal <= -s.risk.daily_loss_limit_usd * self.equity() / s.risk.starting_capital
        late = now >= t["close"]
        for p in held:
            fills = self._position_fills(now, p)
            if fills is None:
                continue
            snap = snaps.get(p["symbol"])
            q = snap.quote if snap is not None else None
            stale = quote_problem(q, now, max_age)
            reason = None
            if late:
                reason = "closed late: StockPilot wasn't running at the close-out time"
            elif flatten:
                reason = "close-out before the end of the session"
            elif stale:
                continue          # stops, targets and the loss limit are judged on fresh quotes only
            elif q.bid <= p["stop_price"]:
                reason = "stop"
            elif q.bid >= p["target_price"]:
                reason = "target"
            elif loss_hit:
                reason = "daily loss limit"
            if not reason:
                continue
            if stale:
                if not fills.real:
                    # a simulated sale is priced at the quote, so it waits for a fresh one (checked every step)
                    self.db.update("sector_positions", p["id"], note=f"close-out waiting: {stale}")
                    continue
                q = None          # a real market sale doesn't need our quote; it is recorded without one
            self._exit(now, p, q, reason, fills)

    def _record_exit_quotes(self, now: datetime, day: str, t: dict, snaps: Optional[dict] = None) -> None:
        """The close-out prices for the comparisons. Recorded once every covered stock has a fresh quote; if that
        never happens before the close, what there is gets recorded and the stale ones are left out of the scores."""
        if self.db.scalar("SELECT exit_quotes FROM sector_days WHERE day=?", (day,)):
            return
        if snaps is None or not all(sym in snaps for sym in ALL_SYMBOLS):
            try:
                snaps = self.data.get_snapshots(ALL_SYMBOLS)
            except DataUnavailable:
                return
        max_age = self.settings().risk.max_data_age_seconds
        q = {sym: _quote_row(sym, snaps.get(sym), now, max_age) for sym in ALL_SYMBOLS}
        if not all(r.get("fresh") for r in q.values()) and now < t["close"]:
            return                # try again on the next step
        self.db.execute("UPDATE sector_days SET exit_quotes=?, exit_quotes_at=? WHERE day=?",
                        (json.dumps(q), to_iso(now), day))

    def _exit(self, now: datetime, p: dict, q: Optional[Quote], reason: str, fills) -> None:
        """Sell what is still held. Each attempt gets its own client order id (…-out, …-out2, …), so a sale that was
        canceled or only partly filled is never mistaken for the new one."""
        remaining = round(p["qty"] - (p["exit_qty"] or 0), 9)
        n = int(p["exit_attempts"] or 0) + 1
        base = p["entry_client_id"][:-3] + "-out"
        cid = base if n == 1 else f"{base}{n}"
        upd = dict(status="pending_exit", exit_client_id=cid, exit_attempts=n, exit_reason=reason,
                   exit_bid=q.bid if q else None, exit_ask=q.ask if q else None,
                   exit_quote_time=to_iso(q.timestamp) if q else None)
        self.db.update("sector_positions", p["id"], **upd)
        res = fills.sell(cid, p["symbol"], remaining, q)
        self._apply_exit(now, dict(p, **upd), res, q)

    def _apply_exit(self, now: datetime, p: dict, res: FillResult, q: Optional[Quote]) -> None:
        if res.status == "pending":
            self.db.update("sector_positions", p["id"], exit_order_id=res.order_id or None)
            self._real_pending_since.setdefault(p["exit_client_id"], now)
            return
        if res.status != "filled" or res.qty <= 0:
            # nothing sold: back to open; the next attempt uses a NEW client order id
            self.db.update("sector_positions", p["id"], status="open", exit_client_id=None,
                           note=f"sale not filled: {res.note}; will retry")
            return
        held = p["qty"] - (p["exit_qty"] or 0)
        sold = min(res.qty, held)
        mid = q.mid if q is not None else res.price
        exit_qty = (p["exit_qty"] or 0) + sold
        exit_value = (p["exit_value"] or 0) + res.price * sold
        fees = (p["fees"] or 0.0) + self.costs.sell_fees(res.price * sold, sold)
        spread = (p["spread_cost"] or 0.0) + max(0.0, mid - res.price) * sold
        pnl = exit_value - p["entry_price"] * exit_qty - fees      # realized so far (all of it once fully sold)
        done = exit_qty >= p["qty"] - 1e-6
        avg = exit_value / exit_qty
        self.db.update("sector_positions", p["id"], status="closed" if done else "open", exit_qty=exit_qty,
                       exit_value=exit_value, exit_price=avg, exit_time=to_iso(res.time or now),
                       exit_order_id=res.order_id or None, fees=fees, spread_cost=spread, realized_pnl=pnl,
                       exit_client_id=p["exit_client_id"] if done else None,
                       note=res.note if done else f"partly sold: {exit_qty:.6f} of {p['qty']:.6f} sh "
                                                  f"({res.note}); selling the rest")
        if not done:
            self._note("warning", f"sector desk: {p['symbol']} only partly sold",
                       f"{sold:.4f} sh at ${res.price:.2f}; {p['qty'] - exit_qty:.4f} sh still held, selling the rest",
                       p["symbol"], True)
            return
        sign = "+" if pnl >= 0 else "−"
        self._note("success" if pnl >= 0 else "warning", f"sector desk sold {p['symbol']} · {sign}${abs(pnl):.2f}",
                   f"{p['exit_reason']} · ${p['entry_price']:.2f} → ${avg:.2f}", p["symbol"], True)

    def _poll_real_exit(self, now: datetime, p: dict) -> None:
        fills = self._position_fills(now, p)
        if fills is None:
            return
        cid = p["exit_client_id"]
        res = fills.poll(cid)
        if res.status == "pending":
            since = self._real_pending_since.setdefault(cid, now)
            if (now - since).total_seconds() > self.REAL_ORDER_TIMEOUT_S:
                try:
                    fills.cancel(cid)      # the next poll sees what filled; the rest is sold under a new id
                except Exception as exc:
                    log.warning("cancel failed: %s", exc)
            return
        self._real_pending_since.pop(cid, None)
        q = Quote(p["exit_bid"], p["exit_ask"], 0, 0, now) if p["exit_bid"] and p["exit_ask"] else None
        self._apply_exit(now, p, res, q)

    # ================================================================== the day's result
    def _finalize(self, now: datetime, day: str, t: dict, s: AppSettings) -> None:
        row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        if not row["exit_quotes"] and row["decision_quotes"]:
            self._record_exit_quotes(now, day, t)
            row = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,))
        dq = json.loads(row["decision_quotes"] or "{}")
        xq = json.loads(row["exit_quotes"] or "{}")

        def leg(sym: str) -> Optional[tuple[float, float]]:
            # only fresh quotes at both ends count; a stale one leaves this stock out of the scores
            d, x = dq.get(sym), xq.get(sym)
            if not (_usable(d) and _usable(x)):
                return None
            a, b = d.get("ask"), x.get("bid")
            return (a, b) if a and b else None

        baskets: dict[str, Optional[float]] = {}
        for d in DESKS:
            legs = [leg(sym) for sym in d.symbols]
            legs = [x for x in legs if x]
            baskets[d.id] = (sum(b / a - 1 for a, b in legs) / len(legs) * 100) if legs else None
        for b in self.db.query("SELECT * FROM sector_briefs WHERE day=?", (day,)):
            f: dict[str, Any] = {"basket_pct": baskets.get(b["desk"])}
            if b["decision"] == "PICK" and b["valid"] and b["symbol"]:
                lg = leg(b["symbol"])
                if lg:
                    f.update(shadow_entry=lg[0], shadow_exit=lg[1], shadow_pct=(lg[1] / lg[0] - 1) * 100)
            if b["on_time"] and b["valid"] and b["decision"] == "PICK" and not b["lead_choice"]:
                f["lead_choice"] = {"late": "lead_late", "failed": "lead_failed",
                                    "skipped": "lead_skipped"}.get(row["lead_status"] or "", "passed")
            self.db.update("sector_briefs", b["id"], **f)
        pos = self.db.query("SELECT * FROM sector_positions WHERE day=?", (day,))
        closed = [p for p in pos if p["status"] == "closed"]
        gross = sum((p["exit_value"] or p["exit_price"] * p["qty"]) - p["entry_price"] * p["qty"] for p in closed)
        fees = sum(p["fees"] or 0 for p in closed)
        spread = sum(p["spread_cost"] or 0 for p in closed)
        trading = sum(p["realized_pnl"] or 0 for p in closed)
        reqs = self.db.query("SELECT * FROM sector_requests WHERE day=?", (day,))
        costs = [r["cost_usd"] for r in reqs if r["reached"]]
        model_known = all(c is not None for c in costs)
        model_cost = sum(c for c in costs if c is not None)
        tokens = sum((r["prompt_tokens"] or 0) + (r["completion_tokens"] or 0) for r in reqs)
        # the same-sector comparison, fixed at decision time: the same dollars spread evenly over the four covered
        # stocks of each bought name's sector (or over all twelve on a cash day), same entry and exit moments
        lim = self.limits(s)
        deployed = [(p["desk"], p["qty"] * p["entry_price"]) for p in closed]
        if not deployed:
            budget = min(lim["max_names"] * lim["max_position"], row["capital_start"] or lim["equity"])
            deployed = [(d.id, budget / len(DESKS)) for d in DESKS]
            base_label = "all 12 covered stocks, equal weight (cash day)"
        else:
            base_label = "the bought stock's sector, all four names, equal weight"
        base_usd, base_ok = 0.0, bool(dq and xq)
        for desk_id, dollars in deployed:
            syms = DESK_BY_ID[desk_id].symbols
            for sym in syms:
                lg = leg(sym)
                if not lg:
                    base_ok = False
                    continue
                d = dollars / len(syms)
                qty = d / lg[0]
                base_usd += qty * (lg[1] - lg[0]) - self.costs.sell_fees(qty * lg[1], qty)
        deployed_usd = sum(d for _k, d in deployed)
        scanner = self.scanner_pnl(day) if self.scanner_pnl else None
        result = {
            "trading_usd": trading, "gross_usd": gross, "fees_usd": fees, "spread_usd": spread,
            "model_cost_usd": model_cost if model_known else None, "model_cost_known": model_known, "tokens": tokens,
            "net_usd": trading - model_cost if model_known else None,
            "baseline_usd": base_usd if base_ok else None, "baseline_label": base_label, "baskets": baskets,
            "deployed_usd": deployed_usd if closed else 0.0, "baseline_dollars": deployed_usd,
            "scanner": scanner, "positions": len(closed), "fills_label": row["fills_label"],
            "fills_account": row["fills_account"],
            "stale_quotes": sorted(sym for sym in ALL_SYMBOLS if not (_usable(dq.get(sym)) and _usable(xq.get(sym)))),
        }
        self.db.execute("UPDATE sector_days SET status='closed', finalized_at=?, result_json=? WHERE day=?",
                        (to_iso(now), json.dumps(result), day))
        sign = "+" if trading >= 0 else "−"
        msg = (f"sector portfolio {sign}${abs(trading):.2f} after spread and fees"
               + (f", {('+' if base_usd >= 0 else '−')}${abs(base_usd):.2f} for the same-sector comparison" if base_ok else "")
               + (f", scanner {('+' if scanner['net_usd'] >= 0 else '−')}${abs(scanner['net_usd']):.2f}" if scanner else ""))
        self._note("info", "sector desk: day closed", msg, None, True)

    # ================================================================== history for prompts and the screen
    def history_lines(self, desk_id: str, before_day: str, n: int = 8) -> list[str]:
        rows = self.db.query("SELECT b.*, p.realized_pnl, p.entry_price, p.exit_price, p.status AS pstatus "
                             "FROM sector_briefs b LEFT JOIN sector_positions p ON p.day=b.day AND p.symbol=b.symbol "
                             "WHERE b.desk=? AND b.day<? ORDER BY b.day DESC LIMIT ?", (desk_id, before_day, n))
        out = []
        for r in rows:
            basket = f"; {DESK_BY_ID[desk_id].name.lower()} basket {r['basket_pct']:+.2f}%" if r["basket_pct"] is not None else ""
            if r["state"] in ("missing", "failed", "researching") or (r["missing_at_cutoff"] and not r["on_time"]):
                out.append(f"{r['day']}: no brief on time" + (" (arrived late)" if r["state"] == "answered" else "") + basket)
                continue
            if not r["valid"]:
                out.append(f"{r['day']}: {r['decision'] or '?'} {r['symbol'] or ''} not verified "
                           f"({(r['validation_note'] or '')[:120]}){basket}")
                continue
            if r["decision"] == "PASS":
                out.append(f"{r['day']}: PASS{basket}")
                continue
            took = {"bought": "lead BOUGHT", "passed": "lead passed"}.get(r["lead_choice"] or "", "not traded")
            money = ""
            if r["pstatus"] == "closed" and r["realized_pnl"] is not None:
                money = f", {('+' if r['realized_pnl'] >= 0 else '-')}${abs(r['realized_pnl']):.2f} " \
                        f"(${r['entry_price']:.2f} -> ${r['exit_price']:.2f})"
            elif r["pstatus"] == "not_filled":
                money = ", not filled (price above your max)"
            move = f"; pick from the open decision to the close-out {r['shadow_pct']:+.2f}%" if r["shadow_pct"] is not None else ""
            out.append(f"{r['day']}: PICK {r['symbol']} (max ${r['max_entry_price'] or 0:.2f}) - {took}{money}{move}{basket}")
        return out

    def record_line(self, desk_id: str, before_day: str) -> str:
        st = desk_stats(self.db, desk_id, before_day)
        if st["days"] == 0:
            return "no record yet"
        parts = [f"{st['days']} sessions: {st['picks']} picks, {st['passes']} passes, {st['no_brief']} without a timely brief"]
        if st["scored"]:
            parts.append(f"picks averaged {st['avg_pick_pct']:+.2f}% from the open decision to the close-out, beating "
                         f"their sector basket {st['beat']} of {st['scored']} times")
        if st["bought"]:
            parts.append(f"{st['bought']} bought, ${st['bought_usd']:+.2f} realized")
        return "; ".join(parts)

    # ================================================================== StarNet requests (background)
    def _create_request(self, day: str, role: str, session_id: str, agent: str, body: dict, now: datetime) -> int:
        existing = self.db.query_one("SELECT id FROM sector_requests WHERE day=? AND role=?", (day, role))
        if existing:
            return int(existing["id"])
        key = f"stockpilot-sector-{role}-{day}-{uuid.uuid4().hex[:12]}"
        return self.db.insert("sector_requests", day=day, role=role, idempotency_key=key, session_id=session_id,
                              agent=agent, body=json.dumps(body, sort_keys=True), status="queued", created_at=to_iso(now))

    def _submit(self, rid: int) -> None:
        with self._lock:
            if rid in self._inflight:
                return
            self._inflight.add(rid)
        self._futures.append(self._pool.submit(self._run, rid))

    def _run(self, rid: int) -> None:
        try:
            self._process(rid)
        except Exception as exc:
            log.exception("sector desk request failed")
            self.db.update("sector_requests", rid, status="failed", error_kind="internal", error=str(exc)[:500])
            self._on_failed(rid)
        finally:
            with self._lock:
                self._inflight.discard(rid)

    def _client(self, s: AppSettings, key: str) -> StarNetClient:
        sig = (s.starnet.address, s.starnet.timeout_seconds, key, threading.get_ident())
        c = self._clients.get(sig)
        if c is None:
            c = self._clients[sig] = self.client_factory(s, key)
        return c

    def _cost(self, s: AppSettings, pin: int, pout: int) -> Optional[float]:
        sn = s.starnet
        if sn.cost_mode == "free":
            return 0.0
        if sn.cost_mode == "per_token" and (sn.input_usd_per_mtok > 0 or sn.output_usd_per_mtok > 0):
            return (pin * sn.input_usd_per_mtok + pout * sn.output_usd_per_mtok) / 1e6
        return None

    def _process(self, rid: int) -> None:
        row = self.db.query_one("SELECT * FROM sector_requests WHERE id=?", (rid,))
        if row is None or row["status"] not in ("queued", "sent"):
            return
        s = self.settings()
        body = json.loads(row["body"])
        attempts, reached = int(row["attempts"] or 0), bool(row["reached"])
        first_sent = from_iso(row["first_sent_at"])
        key = (self.api_key() or "").strip()
        err: Optional[StarNetError] = None
        for i in range(self.MAX_ATTEMPTS):
            attempts += 1
            t_send = self.now()
            first_sent = first_sent or t_send
            self.db.update("sector_requests", rid, status="sent", attempts=attempts, first_sent_at=to_iso(first_sent))
            client = None
            try:
                client = self._client(s, key)
                comp = client.complete(body, row["idempotency_key"], session_id=row["session_id"])
            except StarNetError as e:
                err = e
                reached = reached or e.reached
                self.db.update("sector_requests", rid, reached=int(reached))
                retry = e.kind in ("offline", "timeout", "server") or e.status == 429
                if retry and i + 1 < self.MAX_ATTEMPTS:
                    self.sleep(self.RETRY_DELAYS[min(i, len(self.RETRY_DELAYS) - 1)])
                    continue
                break
            received = self.now()
            ep = client._endpoint
            self.db.update("sector_requests", rid, status="answered", reached=1, received_at=to_iso(received),
                           response_seconds=round((received - first_sent).total_seconds(), 2),
                           starnet_status=comp.status, starnet_version=ep.version if ep else "",
                           endpoint=ep.base_url if ep else "", prompt_tokens=comp.prompt_tokens,
                           completion_tokens=comp.completion_tokens,
                           cost_usd=self._cost(s, comp.prompt_tokens, comp.completion_tokens),
                           run_id=comp.run_id, raw=comp.content[:6000], error_kind=None, error=None)
            self.last_error = ""
            if row["role"] == "lead":
                self._on_lead(row["day"], received, comp)
            else:
                self._on_brief(row["day"], row["role"], received, comp, s)
            return
        assert err is not None
        self.last_error = str(err)
        self.db.update("sector_requests", rid, status="failed", error_kind=err.kind, error=str(err)[:500],
                       reached=int(reached))
        self._on_failed(rid)

    def _on_failed(self, rid: int) -> None:
        row = self.db.query_one("SELECT * FROM sector_requests WHERE id=?", (rid,))
        why = {"interrupted": "StarNet lost the run before it finished; not re-sent, so it is never paid for twice",
               "offline": "StarNet isn't running or isn't reachable"}.get(row["error_kind"] or "", row["error"] or "failed")
        if row["role"] == "lead":
            self.db.execute("UPDATE sector_days SET lead_status='failed', lead_note=? WHERE day=? AND lead_status='sent'",
                            (f"the lead got no answer from StarNet ({why}); the portfolio holds cash", row["day"]))
            self._note("warning", "sector lead: no decision", why[:300], None, True)
        else:
            self.db.execute("UPDATE sector_briefs SET state='failed', validation_note=? WHERE day=? AND desk=?",
                            (f"no brief: {why}"[:400], row["day"], row["role"]))
            self._note("warning", f"{DESK_BY_ID[row['role']].name} agent: no brief", why[:300], None, True)

    def _on_brief(self, day: str, desk_id: str, received: datetime, comp, s: AppSettings) -> None:
        desk = DESK_BY_ID[desk_id]
        drow = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,)) or {}
        deadline = from_iso(drow.get("deadline_at"))
        brief = self.db.query_one("SELECT * FROM sector_briefs WHERE day=? AND desk=?", (day, desk_id))
        on_time = int(deadline is not None and received <= deadline and not (brief or {}).get("missing_at_cutoff"))
        pre = {r["symbol"]: r for r in json.loads((brief or {}).get("premarket_start") or "[]")}
        fields: dict[str, Any] = {"state": "answered", "on_time": on_time, "received_at": to_iso(received)}
        try:
            if comp.status != "completed":
                raise ValueError(f"StarNet run ended '{comp.status}'" + (f": {comp.error}" if comp.error else ""))
            data = prompts.parse_answer(comp.content)
            sym = str(data.get("symbol") or "").upper()
            v = prompts.validate_brief(data, desk, received, s.sectors.max_source_age_hours,
                                       (pre.get(sym) or {}).get("price"))
            fields.update(valid=int(v["valid"]), decision=v["decision"] or None, symbol=v["symbol"],
                          what_changed=v["what_changed"], scope=v["scope"], affected=json.dumps(v["affected"]),
                          source_url=v["source_url"], source_title=v["source_title"],
                          source_published_at=v["source_published_at"], already_moved=v["already_moved"],
                          why_remains=v["why_remains"], max_entry_price=v["max_entry_price"],
                          stop_loss_pct=v["stop_loss_pct"], confidence=v["confidence"], peer_read=v["peer_read"],
                          validation_note=v["note"])
        except Exception as exc:
            fields.update(valid=0, decision=None, validation_note=f"unusable answer: {exc}"[:400])
        self.db.execute(f"UPDATE sector_briefs SET {', '.join(k + '=?' for k in fields)} WHERE day=? AND desk=?",
                        (*fields.values(), day, desk_id))
        what = (f"PICK {fields.get('symbol')}" if fields.get("decision") == "PICK" else fields.get("decision") or "no usable answer")
        if not on_time:
            what = "LATE brief (not used): " + what
        elif not fields.get("valid"):
            what += " — not verified"
        self._note("info" if on_time and fields.get("valid") else "warning", f"{desk.name} agent: {what}",
                   (fields.get("what_changed") or fields.get("validation_note") or "")[:300], fields.get("symbol"),
                   bool(on_time))

    def _on_lead(self, day: str, received: datetime, comp) -> None:
        drow = self.db.query_one("SELECT * FROM sector_days WHERE day=?", (day,)) or {}
        noms = {b["symbol"] for b in self.nominations(day)}
        s = self.settings()
        try:
            if comp.status != "completed":
                raise ValueError(f"StarNet run ended '{comp.status}'")
            dec = prompts.validate_lead(prompts.parse_answer(comp.content), noms, self.limits(s)["max_names"])
        except Exception as exc:
            dec = {"decision": "CASH", "buys": [], "passed": [], "summary": "", "note": f"unusable answer: {exc}"[:300]}
        self.db.execute("UPDATE sector_days SET lead_received_at=? WHERE day=?", (to_iso(received), day))
        lead_by = from_iso(drow.get("lead_by_at"))
        if drow.get("lead_status") == "sent" and (lead_by is None or received > lead_by):
            # the deadline is judged by when the answer actually arrived, not by when the engine next looked
            self.db.execute("UPDATE sector_days SET decision_json=? WHERE day=?", (json.dumps(dec), day))
            self._lead_too_late(day, received, lead_by)
            return
        if drow.get("lead_status") != "sent":
            # too late (or the app gave up): kept for the record, never traded
            self.db.execute("UPDATE sector_days SET decision_json=?, lead_note=COALESCE(lead_note,'') || ? WHERE day=?",
                            (json.dumps(dec), f" · the answer arrived at {received.astimezone(ET):%H:%M:%S} and was not used",
                             day))
            return
        self.db.execute("UPDATE sector_days SET lead_status='answered', decision_json=?, decided_at=?, lead_note=? "
                        "WHERE day=? AND lead_status='sent'", (json.dumps(dec), to_iso(received), dec.get("note") or "", day))

    def _lead_too_late(self, day: str, received: datetime, lead_by: Optional[datetime]) -> None:
        by = f"the {lead_by.astimezone(ET):%H:%M:%S} deadline" if lead_by else "its deadline"
        n = self.db.execute(
            "UPDATE sector_days SET lead_status='late', lead_note=? WHERE day=? AND lead_status IN ('sent','answered')",
            (f"the lead's answer arrived at {received.astimezone(ET):%H:%M:%S}, after {by}; not used, the portfolio "
             "holds cash", day))
        if getattr(n, "rowcount", 1):
            self._note("warning", "sector lead: answer too late", f"it arrived after {by}; the portfolio holds cash",
                       None, True)

    def _note(self, level: str, title: str, msg: str, symbol: Optional[str] = None, notify: bool = False) -> None:
        self.notes.put((level, title, msg, symbol, notify))


# ====================================================================== statistics
def desk_stats(db: Database, desk_id: str, before_day: Optional[str] = None) -> dict:
    ensure_schema(db)
    sql = ("SELECT b.*, p.realized_pnl, p.status AS pstatus FROM sector_briefs b LEFT JOIN sector_positions p "
           "ON p.day=b.day AND p.symbol=b.symbol JOIN sector_days d ON d.day=b.day WHERE b.desk=? AND d.status='closed'")
    args: list = [desk_id]
    if before_day:
        sql += " AND b.day<?"
        args.append(before_day)
    rows = db.query(sql, args)
    picks = [r for r in rows if r["on_time"] and r["valid"] and r["decision"] == "PICK"]
    scored = [r for r in picks if r["shadow_pct"] is not None and r["basket_pct"] is not None]
    bought = [r for r in picks if r["pstatus"] == "closed"]
    return {
        "days": len(rows), "picks": len(picks),
        "passes": sum(1 for r in rows if r["on_time"] and r["valid"] and r["decision"] == "PASS"),
        "no_brief": sum(1 for r in rows if not r["on_time"]),
        "late": sum(1 for r in rows if r["state"] == "answered" and not r["on_time"]),
        "unverified": sum(1 for r in rows if r["on_time"] and not r["valid"]),
        "scored": len(scored), "beat": sum(1 for r in scored if r["shadow_pct"] > r["basket_pct"]),
        "avg_pick_pct": (sum(r["shadow_pct"] for r in scored) / len(scored)) if scored else None,
        "wins": sum(1 for r in scored if r["shadow_pct"] > 0),
        "bought": len(bought), "bought_usd": sum(r["realized_pnl"] or 0 for r in bought),
        "taken": sum(1 for r in picks if r["lead_choice"] == "bought"),
    }
