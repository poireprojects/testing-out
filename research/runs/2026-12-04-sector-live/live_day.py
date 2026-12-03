"""Real sector-desk verification: the real StockPilot desk code, a real StarNet sidecar running a real model, paper only.

  live_day.py rehearsal OUTDIR   Tonight. The next session's schedule on a manual clock: research at 8:30, the 9:20
                                 cutoff, the lead at 9:30. StarNet and the model run in real time; the clock is held
                                 at 9:00 while the agents research, and the real minutes each brief took are reported
                                 against the 50-minute window. Quotes are the latest real ones with their own
                                 timestamps, so at 9:30 they are hours old: the lead is told they aren't usable and
                                 nothing fills. No close, no result.
  live_day.py live OUTDIR        A trading day on the real clock. Start it before 8:30 New York time; it runs the
                                 desk every 2 s until 16:05 and then writes the summary. Safe to restart with the same
                                 OUTDIR: unanswered StarNet requests are resent with the same Idempotency-Key.

Real here: StarNet /v1 (provider and model from its own environment), the agents' web research, the desk, its
checks, the lead, the schedule (live), quotes from Alpaca's data API (live), fees and the result. Fills are simulated
at the quote (the desk's default): a buy at the live ask, a sale at the live bid. No order is sent anywhere.

Env: STARNET_URL (default http://127.0.0.1:8787), STARNET_KEY_FILE (the StarNet /v1 key), optional
SP_IN_USD_PER_MTOK / SP_OUT_USD_PER_MTOK (the model's prices, to show the cost in dollars)."""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stockpilot.clock import ET, ManualClock, MarketCalendar  # noqa: E402
from stockpilot.config import AppSettings  # noqa: E402
from stockpilot.credentials import AlpacaKeys  # noqa: E402
from stockpilot.models import Snapshot  # noqa: E402
from stockpilot.sectors.desk import SectorDesk  # noqa: E402
from stockpilot.sectors.report import sector_view  # noqa: E402
from stockpilot.starnet.client import StarNetClient  # noqa: E402
from stockpilot.storage.db import Database  # noqa: E402

mode, out = sys.argv[1], Path(sys.argv[2])
assert mode in ("rehearsal", "live"), __doc__
out.mkdir(parents=True, exist_ok=True)
URL = os.environ.get("STARNET_URL", "http://127.0.0.1:8787")
KEY = Path(os.environ.get("STARNET_KEY_FILE", "/tmp/sn-home/key")).read_text().strip()
logf = open(out / "run.log", "a")


def say(*a):
    msg = datetime.now(ET).strftime("%H:%M:%S ET ") + " ".join(str(x) for x in a)
    print(msg, flush=True)
    logf.write(msg + "\n")
    logf.flush()


class YahooLast:
    """Rehearsal-only stand-in when Alpaca's data API is unavailable: the last trade from Yahoo's chart endpoint,
    with its own timestamp and no bid/ask. The desk treats a quote without bid/ask as not usable."""

    def get_snapshots(self, symbols):
        import httpx
        out_ = {}
        for s in symbols:
            try:
                r = httpx.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1d&range=5d",
                              headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                m = r.json()["chart"]["result"][0]["meta"]
                t = datetime.fromtimestamp(m["regularMarketTime"], timezone.utc)
                px = float(m["regularMarketPrice"])
                pc = float(m.get("chartPreviousClose") or m.get("previousClose") or px)
                out_[s] = Snapshot(s, px, t, pc, px, px, px, 0, 0, px, 0, t, None)
            except Exception as exc:
                say("yahoo", s, "failed:", exc)
        return out_


def market_data():
    from stockpilot.data.alpaca_data import AlpacaMarketData
    # the environment's network secrets put the real keys on these requests; the values here are placeholders
    d = AlpacaMarketData(AlpacaKeys("placeholder-key", "placeholder-secret"), "iex", 180)
    try:
        snaps = d.get_snapshots(["NVDA"])
        say("Alpaca data OK:", {k: (v.price, v.quote and (v.quote.bid, v.quote.ask), v.timestamp.isoformat())
                                for k, v in snaps.items()})
        return d, "alpaca"
    except Exception as exc:
        say("Alpaca data unavailable:", str(exc)[:200])
        if mode == "live":
            raise SystemExit("live mode needs Alpaca's data API (fresh quotes); fix the data.alpaca.markets secret")
        return YahooLast(), "yahoo-last-trade (no bid/ask)"


settings = AppSettings()
settings.sectors.enabled = True
settings.starnet.address = URL
settings.starnet.timeout_seconds = 3600
inp, outp = os.environ.get("SP_IN_USD_PER_MTOK"), os.environ.get("SP_OUT_USD_PER_MTOK")
if inp and outp:
    settings.starnet.cost_mode = "per_token"
    settings.starnet.input_usd_per_mtok, settings.starnet.output_usd_per_mtok = float(inp), float(outp)

cal = MarketCalendar()
db = Database(out / "paper.db", "paper")
data, data_kind = market_data()
try:
    info = StarNetClient(URL, KEY).check()
    say("StarNet", info.get("version"), "agents:", info.get("agents"), "| data:", data_kind)
except Exception as exc:
    say("StarNet check failed:", exc, "| data:", data_kind)

if mode == "live":
    now = lambda: datetime.now(timezone.utc)  # noqa: E731
    clock = None
else:
    day = cal.next_session(datetime.now(timezone.utc)).open.astimezone(ET).date()
    clock = ManualClock(datetime(day.year, day.month, day.day, 8, 30, 10, tzinfo=ET))
    now = clock.now
    say("rehearsal day", day.isoformat())

desk = SectorDesk(db, lambda: settings, now, cal, data, mode="paper", api_key=lambda: KEY,
                  client_factory=lambda s, k: StarNetClient(URL, k, timeout_s=s.starnet.timeout_seconds))
say("resent after restart:", desk.resume())


def emit(level, kind, title, message, symbol=None, notify=False):
    say(f"[{level}] {title}: {message}" + (f" ({symbol})" if symbol else ""))


def step(t=None):
    if clock is not None and t is not None:
        clock.set(t)
    desk.tick(now())
    desk.pump(emit)


def dump(tag):
    today = now().astimezone(ET).date().isoformat()
    view = sector_view(db, settings, now(), mode="paper", calendar=cal, busy=desk.busy())
    rows = {
        "requests": db.query("SELECT role, session_id, status, attempts, prompt_tokens, completion_tokens, "
                             "response_seconds, first_sent_at, received_at, error_kind, error FROM sector_requests "
                             "WHERE day=?", (today,)),
        "briefs": db.query("SELECT * FROM sector_briefs WHERE day=?", (today,)),
        "day": db.query_one("SELECT * FROM sector_days WHERE day=?", (today,)),
        "positions": db.query("SELECT * FROM sector_positions WHERE day=?", (today,)),
        "lead_raw": db.query("SELECT raw FROM sector_requests WHERE day=? AND role='lead'", (today,)),
        "brief_raw": db.query("SELECT role, raw FROM sector_requests WHERE day=? AND role!='lead'", (today,)),
    }
    (out / f"{tag}.view.json").write_text(json.dumps(view, indent=2, default=str))
    (out / f"{tag}.rows.json").write_text(json.dumps(rows, indent=2, default=str))
    say(f"wrote {tag}.view.json and {tag}.rows.json")
    return view, rows


def wait_busy(label, t0):
    while desk.busy():
        time.sleep(15)
        desk.pump(emit)
        say(f"{label}: still working: {desk.busy()} ({(time.time() - t0) / 60:.1f} real min)")
    desk.pump(emit)


if mode == "rehearsal":
    d = clock.now().astimezone(ET).date()
    at = lambda h, m, s=0: datetime(d.year, d.month, d.day, h, m, s, tzinfo=ET)  # noqa: E731
    step(at(8, 30, 10))
    t0 = time.time()
    step(at(9, 0))                                # held here while the agents research in real time
    wait_busy("research", t0)
    for r in db.query("SELECT role, response_seconds, status FROM sector_requests WHERE day=?", (d.isoformat(),)):
        mins = (r["response_seconds"] or 0) / 60
        say(f"{r['role']}: {r['status']} after {mins:.1f} real min "
            f"({'within' if mins <= 50 else 'OVER'} the 50 min from 8:30 to 9:20)")
    for t in (at(9, 20, 30), at(9, 30, 10)):
        step(t)
    t1 = time.time()
    wait_busy("lead", t1)
    step(at(9, 31))
    step(at(9, 32))
    dump("rehearsal")
else:
    last_dump = 0.0
    while True:
        t = now().astimezone(ET)
        step()
        if time.time() - last_dump > 600:
            dump("progress")
            last_dump = time.time()
        if t.hour > 16 or (t.hour == 16 and t.minute >= 5):
            break
        time.sleep(2)
    desk.wait_idle(60)
    step()
    dump("final")
desk.shutdown()
say("done")
