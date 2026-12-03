"""Premarket sector agents: a full simulated trading day on a controllable clock.

What is real here and what is not: the trading engine, the exchange calendar (holidays, early closes), the sector
desk, StarNet client, validation, sizing and accounting are the real code. Prices come from the built-in DEMO
market simulator, StarNet answers come from a scripted fake (tests/sector_fake.py) and fills are simulated at the
quote. Real StarNet / real quotes / real paper fills are exercised separately (docs/SECTOR-AGENTS.md)."""
from __future__ import annotations

import json
import time as _time
from datetime import date, datetime, timedelta

import pytest

from stockpilot.clock import ET
from stockpilot.config import AppSettings
from stockpilot.sectors.coverage import ALL_SYMBOLS, DESKS, LEAD_SESSION_ID
from stockpilot.sectors.desk import SectorDesk, desk_stats
from stockpilot.sectors.fills import QuoteFills
from stockpilot.starnet.client import StarNetClient
from stockpilot.storage.db import from_iso
from tests.harness import make_rig
from tests.sector_fake import KEY, SectorStarNet

DAY = date(2026, 12, 1)            # an ordinary Tuesday
EARLY = date(2026, 11, 27)          # day after Thanksgiving: the market closes at 13:00
HOLIDAY = date(2026, 11, 26)        # Thanksgiving
EXTRA = tuple(ALL_SYMBOLS + [d.context_etf for d in DESKS])


def et(d: date, hh: int, mm: int, ss: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=ET)


def build(tmp_path, fake: SectorStarNet, day: date = DAY, start=(8, 25), settings=None, name="paper"):
    s = settings or AppSettings()
    s.sectors.enabled = True
    s.starnet.cost_mode = "per_token"
    s.starnet.input_usd_per_mtok, s.starnet.output_usd_per_mtok = 3.0, 15.0
    sess_open = et(day, 9, 30)
    offset = (et(day, *start) - sess_open).total_seconds() / 60
    rig = make_rig(tmp_path, day=day, mode="paper", settings=s, extra_symbols=EXTRA, start_offset_min=offset,
                   universe_size=30)
    attach(rig, fake)
    return rig


def attach(rig, fake: SectorStarNet, fills_factory=None, data=None) -> SectorDesk:
    """A new desk on the same database: also how a restart is simulated."""
    if rig.engine.sectors is not None:
        rig.engine.sectors.shutdown()
    desk = SectorDesk(rig.db, lambda: rig.engine.settings, rig.clock.now, rig.calendar, data or rig.data, mode="paper",
                      api_key=lambda: KEY, costs=rig.engine.costs, sleep=lambda s: None,
                      client_factory=lambda s, k: StarNetClient("http://127.0.0.1:8787", k, transport=fake.transport()),
                      fills_factory=fills_factory or (lambda: QuoteFills(rig.clock.now)),
                      scanner_pnl=rig.engine.scanner_day)
    rig.engine.sectors = desk
    return desk


def advance(rig, until: datetime, step: float = 30.0) -> None:
    while rig.clock.now() < until:
        rig.clock.advance(min(step, max(1.0, (until - rig.clock.now()).total_seconds())))
        rig.engine.step()


def wait_for(fn, timeout: float = 15.0):
    end = _time.monotonic() + timeout
    while _time.monotonic() < end:
        v = fn()
        if v:
            return v
        _time.sleep(0.02)
    raise AssertionError("condition not reached")


def prev_close(rig, sym: str) -> float:
    return rig.data.get_snapshots([sym])[sym].prev_close


def pick(sym: str, mx: float, day: date = DAY, scope="company") -> dict:
    return {"decision": "PICK", "symbol": sym, "what_changed": f"{sym} raised its quarterly guidance overnight.",
            "scope": scope, "affected": [sym], "source_url": f"https://investor.example.com/{sym.lower()}-8k",
            "source_title": f"{sym} 8-K", "source_published_at": f"{day.isoformat()}T07:00:00-05:00",
            "already_moved": "up about 1% premarket", "why_opportunity_remains": "guidance raise is larger than the move",
            "max_entry_price": round(mx, 2), "stop_loss_pct": 1.0, "confidence": 0.7,
            "peer_read": "peers flat; no group-wide news"}


PASS = {"decision": "PASS", "symbol": None, "what_changed": "nothing new since the close", "scope": "none",
        "affected": [], "source_url": None, "source_title": None, "source_published_at": None,
        "already_moved": "flat", "why_opportunity_remains": "", "max_entry_price": None, "stop_loss_pct": None,
        "confidence": 0.5, "peer_read": "quiet"}


def lead_buy(*buys) -> dict:
    return {"decision": "TRADE", "summary": "the semis pick has room after the premarket move",
            "buys": [{"symbol": s, "dollars": 50, "stop_loss_pct": 1.0, "target_pct": 3.0,
                      "reason": f"{s}: guidance beat and a tight spread"} for s in buys],
            "passed": [{"symbol": "JPM", "reason": "the move is already done"}]}


def day_row(rig, day=DAY):
    return rig.db.query_one("SELECT * FROM sector_days WHERE day=?", (day.isoformat(),))


def briefs(rig, day=DAY):
    return {b["desk"]: b for b in rig.db.query("SELECT * FROM sector_briefs WHERE day=?", (day.isoformat(),))}


# ------------------------------------------------------------------------------------------------ the full day
def test_full_session_research_cutoff_decision_fills_close(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    nvda = prev_close(rig, "NVDA")
    fake.answers = {"stockpilot-semis": pick("NVDA", nvda * 1.04), "stockpilot-banks": PASS,
                    "stockpilot-airlines": pick("DAL", prev_close(rig, "DAL") * 1.04),
                    LEAD_SESSION_ID: lead_buy("NVDA")}
    # the three research jobs must be in flight AT THE SAME TIME (a barrier only opens when all three arrive)
    import threading
    fake.barrier = threading.Barrier(3)
    fake.barrier_sessions = {"stockpilot-semis", "stockpilot-banks", "stockpilot-airlines"}
    fake.gates["stockpilot-airlines"] = threading.Event()        # the airlines agent will be late

    advance(rig, et(DAY, 8, 29, 50))
    assert day_row(rig) is None                                   # nothing before 8:30
    advance(rig, et(DAY, 8, 30, 10), step=10)
    assert day_row(rig)["status"] == "researching"
    wait_for(lambda: briefs(rig)["semis"]["state"] == "answered" and briefs(rig)["banks"]["state"] == "answered")
    assert fake.max_active == 3
    sessions = {sid for sid, _k, _b in fake.requests}
    assert sessions == {"stockpilot-semis", "stockpilot-banks", "stockpilot-airlines"}   # three distinct agents
    semis_prompt = fake.user_text("stockpilot-semis")
    assert "NVDA" in semis_prompt and "AMD" in semis_prompt and "09:20" in semis_prompt
    assert "first session" in semis_prompt                         # its own record (none yet)

    advance(rig, et(DAY, 9, 20, 30))
    b = briefs(rig)
    assert b["semis"]["on_time"] == 1 and b["semis"]["valid"] == 1 and b["semis"]["symbol"] == "NVDA"
    assert b["banks"]["decision"] == "PASS"
    assert b["airlines"]["state"] == "researching" and b["airlines"]["missing_at_cutoff"] == 1
    fake.gates["stockpilot-airlines"].set()                        # arrives after the deadline
    wait_for(lambda: briefs(rig)["airlines"]["state"] == "answered")
    assert briefs(rig)["airlines"]["on_time"] == 0                 # LATE: kept, never used

    advance(rig, et(DAY, 9, 30, 2), step=10)
    rig.engine.sectors.wait_idle()
    assert day_row(rig)["lead_status"] in ("answered", "executed")
    lead_prompt = fake.user_text(LEAD_SESSION_ID)
    assert "NVDA" in lead_prompt and "bid" in lead_prompt and "DAL" not in lead_prompt
    answered_at = from_iso(day_row(rig)["decided_at"])
    advance(rig, et(DAY, 9, 30, 30), step=5)
    pos = rig.db.query("SELECT * FROM sector_positions WHERE day=?", (DAY.isoformat(),))
    assert len(pos) == 1 and pos[0]["symbol"] == "NVDA" and pos[0]["status"] == "open"
    p = pos[0]
    assert from_iso(p["entry_time"]) >= answered_at                # filled against a quote fetched AFTER the answer
    assert p["entry_price"] == pytest.approx(p["entry_ask"])       # at the ask: spread paid
    assert p["entry_price"] <= p["max_entry_price"]
    assert p["qty"] * p["entry_price"] == pytest.approx(20.0, rel=1e-3)   # $50 asked, your $20 limit applies
    assert "sized down" in p["size_note"]
    assert briefs(rig)["semis"]["lead_choice"] == "bought"

    advance(rig, et(DAY, 16, 1), step=60)
    p = rig.db.query_one("SELECT * FROM sector_positions WHERE day=?", (DAY.isoformat(),))
    assert p["status"] == "closed"
    assert from_iso(p["exit_time"]) <= et(DAY, 15, 51)            # flattened 10 minutes before the close
    assert p["exit_reason"] in ("close-out before the end of the session", "stop", "target")
    assert p["realized_pnl"] == pytest.approx((p["exit_price"] - p["entry_price"]) * p["qty"] - p["fees"])
    row = day_row(rig)
    assert row["status"] == "closed" and row["fills_label"] == "simulated at quote"
    res = json.loads(row["result_json"])
    assert res["trading_usd"] == pytest.approx(p["realized_pnl"])
    assert res["model_cost_usd"] == pytest.approx(4 * (2000 * 3 + 300 * 15) / 1e6)
    assert res["net_usd"] == pytest.approx(res["trading_usd"] - res["model_cost_usd"])
    assert res["baseline_usd"] is not None and "sector" in res["baseline_label"]
    assert res["scanner"] is not None and "net_usd" in res["scanner"]
    b = briefs(rig)
    assert b["semis"]["shadow_pct"] is not None and b["semis"]["basket_pct"] is not None
    assert fake.runs == 4                                          # 3 briefs + 1 lead, nothing twice
    st = desk_stats(rig.db, "semis")
    assert st["picks"] == 1 and st["bought"] == 1 and st["scored"] == 1
    assert desk_stats(rig.db, "airlines")["late"] == 1


def test_next_day_prompt_carries_the_agents_own_record(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    fake.answers = {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04), "stockpilot-banks": PASS,
                    "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    advance(rig, et(DAY, 8, 31), step=30)
    rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 31), step=30)
    rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 16, 2), step=120)
    nxt = date(2026, 12, 2)
    advance(rig, et(nxt, 8, 31), step=600)
    rig.engine.sectors.wait_idle()
    texts = [[m for m in body["messages"] if m["role"] == "user"][-1]["content"]
             for sid, _k, body in fake.requests if sid == "stockpilot-semis"]
    assert len(texts) == 2
    assert "2026-12-01: PICK NVDA" in texts[1] and "lead BOUGHT" in texts[1] and "semiconductors basket" in texts[1]


# ------------------------------------------------------------------------------------------------ calendar
def test_early_close_flattens_before_one_pm(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake, day=EARLY)
    fake.answers = {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04, day=EARLY),
                    "stockpilot-banks": PASS, "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    advance(rig, et(EARLY, 8, 31))
    rig.engine.sectors.wait_idle()
    assert "closes EARLY at 13:00" in fake.user_text("stockpilot-semis")
    advance(rig, et(EARLY, 9, 31))
    rig.engine.sectors.wait_idle()
    advance(rig, et(EARLY, 13, 2), step=60)
    p = rig.db.query_one("SELECT * FROM sector_positions WHERE day=?", (EARLY.isoformat(),))
    assert p["status"] == "closed" and from_iso(p["exit_time"]) <= et(EARLY, 12, 51)
    row = day_row(rig, EARLY)
    assert row["early_close"] == 1 and row["status"] == "closed"


def test_holiday_and_weekend_do_nothing(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake, day=DAY)
    rig.clock.set(et(HOLIDAY, 8, 29))
    advance(rig, et(HOLIDAY, 10, 0), step=60)
    rig.clock.set(et(date(2026, 11, 28), 8, 29))                 # Saturday
    advance(rig, et(date(2026, 11, 28), 10, 0), step=60)
    assert rig.db.query("SELECT * FROM sector_days") == [] and fake.runs == 0


# ------------------------------------------------------------------------------------------------ honesty
def test_app_started_after_the_deadline_shows_missing_and_holds_cash(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake, start=(9, 24))
    advance(rig, et(DAY, 9, 35))
    row = day_row(rig)
    assert row["status"] in ("missed", "decided") and "wasn't running" in row["research_note"]
    assert all(b["state"] == "missing" for b in briefs(rig).values())
    assert row["lead_status"] == "no_nominations" and fake.runs == 0      # no model charges at all


def test_price_above_the_agents_max_is_not_filled(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    nvda = prev_close(rig, "NVDA")
    # a max price far below the market would fail validation; just below today's open price is the realistic case
    open_px = rig.market.quote("NVDA", et(DAY, 9, 31)).ask
    fake.answers = {"stockpilot-semis": pick("NVDA", min(open_px * 0.97, nvda * 1.2)), "stockpilot-banks": PASS,
                    "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 10, 5), step=15)
    p = rig.db.query_one("SELECT * FROM sector_positions WHERE day=?", (DAY.isoformat(),))
    assert p["status"] == "not_filled" and p["entry_price"] is None
    assert "highest price" in (p["note"] or "") or "no acceptable price" in (p["note"] or "")


def test_unverified_pick_is_shown_but_not_sent_to_the_lead(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    bad = pick("NVDA", prev_close(rig, "NVDA") * 1.04)
    bad["source_url"] = "null"                                    # what small models write instead of null
    fake.answers = {"stockpilot-semis": bad, "stockpilot-banks": PASS, "stockpilot-airlines": PASS,
                    LEAD_SESSION_ID: lead_buy("NVDA")}
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 31)); rig.engine.sectors.wait_idle()
    b = briefs(rig)["semis"]
    assert b["valid"] == 0 and "no primary source link" in b["validation_note"]
    assert day_row(rig)["lead_status"] == "no_nominations" and LEAD_SESSION_ID not in fake.runs_by_session


def test_starnet_offline_means_missing_briefs_and_cash(tmp_path):
    fake = SectorStarNet()
    fake.offline = True
    rig = build(tmp_path, fake)
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    assert all(b["state"] == "failed" for b in briefs(rig).values())
    assert "isn't running" in briefs(rig)["semis"]["validation_note"]
    advance(rig, et(DAY, 9, 31))
    assert day_row(rig)["lead_status"] == "no_nominations"


def test_late_lead_answer_is_recorded_but_never_traded(tmp_path):
    import threading
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    fake.answers = {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04), "stockpilot-banks": PASS,
                    "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    fake.gates[LEAD_SESSION_ID] = threading.Event()
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 51), step=30)                          # lead window is 20 minutes
    assert day_row(rig)["lead_status"] == "late"
    fake.gates[LEAD_SESSION_ID].set()
    rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 10, 0))
    row = day_row(rig)
    assert row["lead_status"] == "late" and json.loads(row["decision_json"])["buys"]
    assert rig.db.query("SELECT * FROM sector_positions") == []


# ------------------------------------------------------------------------------------------------ restarts
def test_restart_during_research_resends_same_keys_without_new_runs(tmp_path):
    import threading
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    fake.answers = {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04), "stockpilot-banks": PASS,
                    "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    gate = threading.Event()
    for d in DESKS:
        fake.gates[d.session_id] = gate                            # all three still researching
    advance(rig, et(DAY, 8, 31))
    wait_for(lambda: fake.runs == 3)
    keys_before = sorted(r["idempotency_key"] for r in rig.db.query("SELECT * FROM sector_requests"))
    # "restart": a new desk on the same database while StarNet is still working on the first requests
    old = rig.engine.sectors
    desk = attach(rig, fake)
    assert desk.resume() == 3
    gate.set()
    desk.wait_idle()
    old.wait_idle()
    assert fake.runs == 3                                           # the resends waited for the same runs
    assert sorted(r["idempotency_key"] for r in rig.db.query("SELECT * FROM sector_requests")) == keys_before
    advance(rig, et(DAY, 9, 31)); desk.wait_idle()
    advance(rig, et(DAY, 9, 32))
    assert fake.runs == 4 and len(rig.db.query("SELECT * FROM sector_positions")) == 1


def test_restart_after_the_trade_never_buys_or_asks_twice(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    fake.answers = {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04), "stockpilot-banks": PASS,
                    "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 32))
    assert rig.db.scalar("SELECT COUNT(*) FROM sector_positions WHERE status='open'") == 1
    runs = fake.runs
    for _ in range(2):                                              # two restarts mid-session
        desk = attach(rig, fake)
        assert desk.resume() == 0
        advance(rig, rig.clock.now() + timedelta(minutes=5))
    assert fake.runs == runs == 4
    assert rig.db.scalar("SELECT COUNT(*) FROM sector_positions") == 1
    # a restart between the lead's answer and the order: the answer is executed exactly once
    rig.db.execute("UPDATE sector_days SET lead_status='executing' WHERE day=?", (DAY.isoformat(),))
    attach(rig, fake)
    advance(rig, rig.clock.now() + timedelta(minutes=1))
    assert rig.db.scalar("SELECT COUNT(*) FROM sector_positions") == 1 and fake.runs == 4


# ------------------------------------------------------------------------------------------------ never with real money
def test_not_created_in_demo_or_live(tmp_path):
    rig = make_rig(tmp_path, mode="demo", universe_size=20)
    assert rig.engine.sectors is None
    with pytest.raises(ValueError):
        SectorDesk(rig.db, lambda: rig.engine.settings, rig.clock.now, rig.calendar, rig.data, mode="live")


def test_disabled_does_nothing(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    rig.engine.settings.sectors.enabled = False
    advance(rig, et(DAY, 10, 0), step=60)
    assert rig.db.query("SELECT * FROM sector_days") == [] and fake.runs == 0
