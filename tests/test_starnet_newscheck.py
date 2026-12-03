"""StarNet news check (shadow mode). Everything here runs against tests/starnet_fake.py or nothing at all:
these are SIMULATED handoffs, not a real StarNet round trip (see docs/STARNET.md for that)."""
from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta, timezone

import pytest

from stockpilot.clock import ET
from stockpilot.config import AppSettings, StarNetSettings
from stockpilot.starnet.client import (StarNetClient, StarNetError, desktop_candidates, parse_listening_port,
                                       parse_startup_log)
from stockpilot.starnet.newscheck import NewsCheck, candidate_rows, display_rows, summarize, validate_answer
from stockpilot.storage.db import Database, to_iso
from tests.harness import enter, make_rig
from tests.starnet_fake import KEY, FakeStarNet

T0 = datetime(2026, 11, 4, 10, 30, tzinfo=ET)


class Clock:
    def __init__(self, t):
        self.t = t

    def now(self):
        return self.t

    def advance(self, s):
        self.t += timedelta(seconds=s)


def nc_for(db, fake: FakeStarNet, clock, settings: StarNetSettings | None = None, key=KEY):
    s = settings or StarNetSettings(enabled=True, address="http://127.0.0.1:8787")
    return NewsCheck(db, lambda: s, clock.now, api_key=lambda: key, sleep=lambda x: None,
                     client_factory=lambda st, k: StarNetClient(st.address, k, transport=fake.transport()))


def trade(db, symbol, status="pending_entry", entry_time=None, pnl=None):
    return db.insert("trades", symbol=symbol, strategy="orb", mode="paper", status=status,
                     session_date=T0.date().isoformat(), created_at=to_iso(T0), entry_time=to_iso(entry_time),
                     realized_pnl=pnl, entry_qty=1.0 if entry_time else 0.0)


def buy(nc, symbol, tid, t=T0):
    return nc.on_buy(mode="paper", symbol=symbol, strategy="orb", strategy_name="opening-range breakout",
                     decision_time=t, trade_id=tid, signal_id=None,
                     decision={"qty": 1.0, "limit_price": 50.0, "notional": 50.0, "stop_price": 49.0,
                               "target_price": 52.0, "reasoning": "rules-only"},
                     setup={"price": 50.0, "stop": 49.0, "target": 52.0, "reasons": ["broke the opening range"],
                            "change_today_pct": 3.1})


def skip(published=T0 - timedelta(hours=14), url="https://ir.example.com/q3"):
    return {"verdict": "SKIP", "reason": "Q3 beat, but management cut Q4 revenue guidance below consensus.",
            "source_url": url, "source_title": "Example Corp Q3 results",
            "source_published_at": published.isoformat() if published else None}


def keep(published=T0 - timedelta(hours=3)):
    return {"verdict": "KEEP", "reason": "Raised full-year guidance; no negative items in the release.",
            "source_url": "https://www.sec.gov/Archives/edgar/data/1/x.htm", "source_title": "8-K",
            "source_published_at": published.isoformat()}


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "paper.db", "paper")


# ---------------------------------------------------------------------------------------------- verdicts
def test_keep_answer_recorded_with_source_time_and_tokens(db):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["AAA"] = keep()
    nc = nc_for(db, fake, clock)
    tid = trade(db, "AAA")
    buy(nc, "AAA", tid)
    nc.wait_idle()
    r = candidate_rows(db)[0]
    assert r["verdict"] == "KEEP" and r["source_url"].startswith("https://www.sec.gov")
    assert r["source_published_at"] and r["prompt_tokens"] == 1200 and r["completion_tokens"] == 150
    assert r["response_seconds"] is not None and r["cost_usd"] is None      # StarNet reports no dollars
    assert r["timing"] == "in_time"                                          # entry still unfilled
    original = json.loads(r["original_decision"])
    assert original["trade_id"] == tid and original["limit_price"] == 50.0


def test_skip_needs_specific_sourced_negative_information(db):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["BBB"] = skip()
    nc = nc_for(db, fake, clock)
    buy(nc, "BBB", trade(db, "BBB"))
    nc.wait_idle()
    r = candidate_rows(db)[0]
    assert r["verdict"] == "SKIP" and "guidance" in r["reason"] and r["validation_note"] == ""


def test_unknown_answer_and_unusable_answers(db):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["CCC"] = fake.default
    nc = nc_for(db, fake, clock)
    buy(nc, "CCC", trade(db, "CCC"))
    nc.wait_idle()
    assert candidate_rows(db)[0]["verdict"] == "UNKNOWN"


@pytest.mark.parametrize("answer,why", [
    (skip(url=None), "no source link"),
    (skip(published=None), "no publication time"),
    (skip(published=T0 + timedelta(minutes=5)), "after the decision time"),
    (skip(published=T0 - timedelta(days=30)), "older than 7 days"),
    ({**skip(), "source_published_at": T0.date().isoformat()}, "too vague"),
    ({**skip(), "reason": ""}, "no reason"),
])
def test_host_downgrades_unsupported_verdicts_to_unknown(answer, why):
    v = validate_answer(answer, T0, 7)
    assert v["verdict"] == "UNKNOWN" and v["raw_verdict"] == "SKIP" and why in v["note"]


def test_placeholder_strings_count_as_missing_and_are_never_shown_as_links(db):
    # the exact answer a real small model gave through StarNet v0.15.5 (round trip of 2026-12-03)
    real = {"verdict": "SKIP", "reason": "No negative information found in recent news and filings published before "
            "the decision time.", "source_url": "null", "source_title": "null", "source_published_at": "null"}
    v = validate_answer(real, T0, 7)
    assert v["verdict"] == "UNKNOWN" and v["raw_verdict"] == "SKIP"
    assert v["source_url"] == "" and v["source_title"] == ""
    assert "no source link" in v["note"] and "no publication time" in v["note"]
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["NUL"] = real
    fake.answers["TXT"] = {**skip(), "source_url": "the company's 8-K"}
    nc = nc_for(db, fake, clock)
    for sym in ("NUL", "TXT"):
        buy(nc, sym, trade(db, sym))
        nc.wait_idle()
    rows = {r["symbol"]: r for r in display_rows(db)}
    assert rows["NUL"]["sourceUrl"] == "" and rows["NUL"]["sourceTitle"] == ""
    assert rows["TXT"]["sourceUrl"] == "" and rows["TXT"]["verdict"] == "UNKNOWN"


def test_request_is_narrow_and_time_bounded(db):
    fake, clock = FakeStarNet(), Clock(T0)
    nc = nc_for(db, fake, clock)
    buy(nc, "DDD", trade(db, "DDD"))
    nc.wait_idle()
    body = fake.bodies[0]
    system, user = body["messages"][0]["content"], body["messages"][1]["content"]
    assert user.startswith("Ticker: DDD") and "2026-11-04 10:30:00 New York time" in user
    assert "sec.gov" in system and "investor-relations" in system and "UNKNOWN" in system
    assert body["response_format"]["type"] == "json_schema" and body["stream"] is False
    assert body["model"] == "starnet-agent"


# ---------------------------------------------------------------------------------------------- timing
def test_answer_after_the_paper_entry_is_late_and_reported_separately(db):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["EEE"] = skip()
    fake.before_answer = lambda sym: clock.advance(90)       # the agent takes 90 s
    nc = nc_for(db, fake, clock)
    tid = trade(db, "EEE", status="closed", entry_time=T0 + timedelta(seconds=2), pnl=-1.25)
    buy(nc, "EEE", tid)
    nc.wait_idle()
    r = candidate_rows(db)[0]
    assert r["timing"] == "late" and r["late_seconds"] == pytest.approx(88, abs=1)
    s = summarize(db)
    assert s["late"] == 1 and s["inTime"] == 0
    assert s["skipInTime"]["count"] == 0 and s["skipLate"]["lossesAvoided"] == pytest.approx(1.25)
    assert s["netBeforeCost"] == 0                 # a late SKIP is never counted as avoided
    assert "most answers arrived late" in s["headline"]


def test_summary_counts_losses_avoided_wins_missed_and_unknown_cost(db):
    fake, clock = FakeStarNet(), Clock(T0)
    nc = nc_for(db, fake, clock)
    fake.answers.update({"L1": skip(), "W1": skip(), "K1": keep(), "U1": fake.default})
    t_l = trade(db, "L1", status="closed", entry_time=T0 + timedelta(minutes=5), pnl=-1.50)
    t_w = trade(db, "W1", status="closed", entry_time=T0 + timedelta(minutes=5), pnl=0.80)
    t_k = trade(db, "K1", status="closed", entry_time=T0 + timedelta(minutes=5), pnl=0.40)
    t_u = trade(db, "U1", status="canceled")
    for sym, tid in (("L1", t_l), ("W1", t_w), ("K1", t_k), ("U1", t_u)):
        buy(nc, sym, tid)
    nc.wait_idle()
    s = summarize(db)
    assert s["candidates"] == 4 and s["usableInTime"] == 3 and s["notEntered"] == 1
    assert s["skipInTime"]["lossesAvoided"] == pytest.approx(1.50)
    assert s["skipInTime"]["winsMissed"] == pytest.approx(0.80)
    assert s["netBeforeCost"] == pytest.approx(0.70)
    assert s["costUnknownCount"] == 4 and s["costKnownUsd"] == 0 and "unknown for 4 requests" in s["netText"]


def test_known_cost_is_subtracted(db):
    fake, clock = FakeStarNet(), Clock(T0)
    s = StarNetSettings(enabled=True, address="http://127.0.0.1:8787", cost_mode="per_token",
                        input_usd_per_mtok=3.0, output_usd_per_mtok=15.0)
    nc = nc_for(db, fake, clock, s)
    fake.answers["L1"] = skip()
    buy(nc, "L1", trade(db, "L1", status="closed", entry_time=T0 + timedelta(minutes=5), pnl=-1.0))
    nc.wait_idle()
    out = summarize(db)
    cost = (1200 * 3.0 + 150 * 15.0) / 1e6
    assert out["costKnownUsd"] == pytest.approx(cost) and out["netAfterKnownCost"] == pytest.approx(1.0 - cost)


# ---------------------------------------------------------------------------------------------- charges
def test_one_request_per_ticker_per_day(db):
    fake, clock = FakeStarNet(), Clock(T0)
    nc = nc_for(db, fake, clock)
    buy(nc, "FFF", trade(db, "FFF"))
    nc.wait_idle()
    buy(nc, "FFF", trade(db, "FFF"), t=T0 + timedelta(hours=1))
    nc.wait_idle()
    assert fake.runs == 1
    rows = candidate_rows(db)
    assert len(rows) == 2 and rows[0]["reused"] == 1 and rows[0]["request_id"] == rows[1]["request_id"]


def test_daily_limit(db):
    fake, clock = FakeStarNet(), Clock(T0)
    nc = nc_for(db, fake, clock, StarNetSettings(enabled=True, address="http://127.0.0.1:8787", max_requests_per_day=1))
    buy(nc, "G1", trade(db, "G1"))
    buy(nc, "G2", trade(db, "G2"))
    nc.wait_idle()
    assert fake.runs == 1 and candidate_rows(db)[0]["timing"] == "not_sent"


def test_timeout_retry_replays_instead_of_paying_twice(db):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["HHH"] = keep()
    fake.timeout_once.add("HHH")
    nc = nc_for(db, fake, clock)
    buy(nc, "HHH", trade(db, "HHH"))
    nc.wait_idle()
    r = candidate_rows(db)[0]
    assert r["verdict"] == "KEEP" and fake.runs == 1 and len(fake.bodies) == 2
    assert fake.bodies[0] == fake.bodies[1]       # byte-identical body under the same Idempotency-Key


def test_restart_resends_same_key_and_starnet_replays(db, tmp_path):
    fake, clock = FakeStarNet(), Clock(T0)
    fake.answers["III"] = skip()
    nc = nc_for(db, fake, clock)
    nc._submit = lambda rid: None                  # the app "dies" right after recording, before sending
    buy(nc, "III", trade(db, "III"))
    req = db.query_one("SELECT * FROM starnet_requests")
    # StarNet already ran it once (e.g. the app crashed while waiting for the answer)
    from stockpilot.starnet.client import StarNetClient as C
    C("http://127.0.0.1:8787", KEY, transport=fake.transport()).complete(json.loads(req["body"]), req["idempotency_key"])
    db.update("starnet_requests", req["id"], status="sent", reached=1)
    nc2 = nc_for(db, fake, clock)                  # app restarted
    assert nc2.resume() == 1
    nc2.wait_idle()
    assert candidate_rows(db)[0]["verdict"] == "SKIP" and fake.runs == 1


def test_interrupted_reservation_is_not_repeated(db):
    fake, clock = FakeStarNet(), Clock(T0)
    nc = nc_for(db, fake, clock)
    nc._submit = lambda rid: None
    buy(nc, "JJJ", trade(db, "JJJ"))
    req = db.query_one("SELECT * FROM starnet_requests")
    fake.interrupted.add(req["idempotency_key"])
    nc2 = nc_for(db, fake, clock)
    nc2.resume()
    nc2.wait_idle()
    row = db.query_one("SELECT * FROM starnet_requests")
    assert row["status"] == "failed" and row["error_kind"] == "interrupted" and row["attempts"] == 1
    assert candidate_rows(db)[0]["timing"] == "no_answer" and fake.runs == 0


# ---------------------------------------------------------------------------------------------- offline / setup
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_starnet_offline_gives_unknown_and_does_not_use_up_the_day(db):
    clock = Clock(T0)
    s = StarNetSettings(enabled=True, address=f"http://127.0.0.1:{_free_port()}")    # nothing listening
    nc = NewsCheck(db, lambda: s, clock.now, api_key=lambda: KEY, sleep=lambda x: None)
    buy(nc, "KKK", trade(db, "KKK"))
    nc.wait_idle()
    row = db.query_one("SELECT * FROM starnet_requests")
    assert row["status"] == "failed" and row["error_kind"] == "offline" and row["reached"] == 0
    assert row["verdict"] == "UNKNOWN" and row["attempts"] == NewsCheck.MAX_ATTEMPTS
    assert candidate_rows(db)[0]["timing"] == "no_answer"
    assert summarize(db)["requestsReached"] == 0                     # nothing could have been billed
    events = []
    nc.pump(lambda *a: events.append(a))
    assert events and "no answer" in events[0][2]


def test_api_disabled_and_bad_key_are_explained():
    off = FakeStarNet(key=None)
    with pytest.raises(StarNetError) as e:
        StarNetClient("http://127.0.0.1:8787", KEY, transport=off.transport()).check()
    assert e.value.kind == "disabled" and "STARNET_API_KEY" in str(e.value)
    with pytest.raises(StarNetError) as e:
        StarNetClient("http://127.0.0.1:8787", "wrong-key-0123456789", transport=FakeStarNet().transport()).check()
    assert e.value.kind == "bad_key"
    ok = StarNetClient("http://127.0.0.1:8787", KEY, transport=FakeStarNet().transport()).check()
    assert ok["version"] == "0.15.4" and "starnet-agent" in ok["agents"]


def test_non_loopback_address_refused():
    with pytest.raises(StarNetError) as e:
        StarNetClient("http://192.168.1.5:8787", KEY).discover()
    assert e.value.kind == "config"


def test_desktop_port_discovery_like_starnet_cli(tmp_path):
    win = "  TCP    127.0.0.1:64769   0.0.0.0:0   LISTENING   10436\r\n  TCP    0.0.0.0:135  0.0.0.0:0  LISTENING  4\r\n"
    assert parse_listening_port(win, 10436, "win32") == 64769
    lsof = "node 10436 me 23u IPv4 0x1 0t0 TCP 127.0.0.1:64770 (LISTEN)"
    assert parse_listening_port(lsof, 10436, "darwin") == 64770
    log = "startup exe=Ok(\"x\")\nspawn_sidecar pid=1 port=1111 listening=true\nspawn_sidecar pid=10436 port=64769 listening=true\n"
    assert parse_startup_log(log) == (10436, 64769)
    app = tmp_path / "ai.skynet.harness"
    (app / "workspaces").mkdir(parents=True)
    (app / "workspaces" / ".starnet-workspace-owner.json").write_text(json.dumps({"pid": 10436}))
    (app / "startup.log").write_text(log)
    assert desktop_candidates(app, pid_alive=lambda p: True, listening_port=lambda p: 0) == [(64769, "desktop app (startup.log)")]
    assert desktop_candidates(app, pid_alive=lambda p: True, listening_port=lambda p: 50000)[0] == (50000, "desktop app (port from the OS)")
    fake = FakeStarNet()
    c = StarNetClient("auto", KEY, transport=fake.transport(), app_dir=app,
                      desktop_lookup=lambda d: [(64769, "desktop app (startup.log)")])
    assert c.discover().base_url == "http://127.0.0.1:64769"


# ---------------------------------------------------------------------------------------------- engine
def _paper_rig(tmp_path, enabled=True):
    s = AppSettings()
    s.starnet.enabled = enabled
    s.starnet.address = "http://127.0.0.1:8787"
    rig = make_rig(tmp_path, start_offset_min=90, mode="paper", settings=s)
    rig.engine.step()
    return rig


def test_engine_hands_paper_buys_to_starnet_without_touching_the_order(tmp_path):
    fake = FakeStarNet()
    rig = _paper_rig(tmp_path)
    fake.answers["SPY"] = skip(published=rig.clock.now() - timedelta(hours=10))
    nc = rig.engine.news
    nc.api_key = lambda: KEY
    nc.sleep = lambda x: None
    nc.client_factory = lambda st, k: StarNetClient(st.address, k, transport=fake.transport())
    t = enter(rig, "SPY")
    nc.wait_idle()
    rig.engine.step()                                    # pump the note into the activity log
    assert t["status"] in ("pending_entry", "open")
    entries = [o for o in rig.broker.state.orders.values() if o["side"] == "buy"]
    assert len(entries) == 1                             # bought exactly as without StarNet
    row = candidate_rows(rig.db)[0]
    assert row["trade_id"] == t["id"] and row["verdict"] == "SKIP"
    assert row["timing"] == "late"                       # the sim broker fills at once: the answer came after
    assert rig.db.trade(t["id"])["status"] == "open"     # a SKIP never cancels anything
    ev = rig.db.query("SELECT title FROM events WHERE title LIKE 'StarNet news check%'")
    assert ev and "SKIP" in ev[0]["title"]


def test_engine_with_starnet_off_or_outside_paper_sends_nothing(tmp_path):
    fake = FakeStarNet()
    rig = _paper_rig(tmp_path, enabled=False)
    rig.engine.news.client_factory = lambda st, k: StarNetClient(st.address, k, transport=fake.transport())
    enter(rig, "SPY")
    assert fake.bodies == [] and candidate_rows(rig.db) == []
    (tmp_path / "d").mkdir(); (tmp_path / "l").mkdir()
    demo = make_rig(tmp_path / "d", start_offset_min=90)
    live_like = make_rig(tmp_path / "l", start_offset_min=90, mode="live")
    assert demo.engine.news is None and live_like.engine.news is None
