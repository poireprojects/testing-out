"""1.4.1 regression tests for the sector desk: one per failure found after 1.4.0.

1. A sale that only partly fills must keep the rest of the position and sell it under a NEW client order id.
2. After a restart, a position is only ever traded with the fill method AND account that opened it.
3. Fills, stops/targets and the comparison prices use fresh quotes only.
4. The lead's deadline is judged by when its answer actually arrived, not by when the engine next looked.

Same setup as tests/test_sector_desk.py: real engine, calendar, desk and StarNet client on a manual clock, DEMO
prices, a scripted StarNet stand-in. The "real" paper account below is a stand-in too (FakePaperAccount)."""
from __future__ import annotations

import dataclasses
import json
import threading
from datetime import timedelta

import pytest

from stockpilot.sectors.coverage import LEAD_SESSION_ID
from stockpilot.sectors.desk import SCHEMA_SQL, ensure_schema
from stockpilot.sectors.fills import FillResult, QuoteFills
from stockpilot.storage.db import Database, from_iso
from tests.sector_fake import SectorStarNet
from tests.test_sector_desk import DAY, PASS, advance, attach, build, day_row, et, lead_buy, pick, prev_close


class FakePaperAccount:
    """Stands in for a SEPARATE Alpaca paper account (AlpacaPaperFills): orders are kept by client order id, a
    resend of a known id returns the existing order (as Alpaca does), and sales can be scripted to fill partly."""
    kind = "alpaca_paper"
    label = "Alpaca paper fills"
    real = True

    def __init__(self, account: str, now):
        self.account, self.now = account, now
        self.orders: dict[str, FillResult] = {}
        self.calls: list[tuple] = []
        self.sell_script: list[str] = []

    def buy(self, cid, symbol, qty, limit, quote):
        self.calls.append(("buy", cid, symbol, qty))
        if cid in self.orders:
            return self.orders[cid]
        self.orders[cid] = FillResult("filled", qty, quote.ask, self.now(), "paper fill", f"o-{cid}")
        return self.orders[cid]

    def sell(self, cid, symbol, qty, quote):
        self.calls.append(("sell", cid, symbol, qty))
        if cid in self.orders:                       # Alpaca: duplicate client id -> the existing order
            return self.orders[cid]
        px = quote.bid if quote is not None else 100.0
        mode = self.sell_script.pop(0) if self.sell_script else "fill"
        if mode == "partial":                        # accepted; later: half filled, the rest canceled
            self.orders[cid] = FillResult("filled", qty / 2, px, self.now(), "partly filled, rest canceled", f"o-{cid}")
            return FillResult("pending", note="accepted", order_id=f"o-{cid}")
        self.orders[cid] = FillResult("filled", qty, px, self.now(), "paper fill", f"o-{cid}")
        return self.orders[cid]

    def poll(self, cid):
        return self.orders.get(cid, FillResult("pending", note="not found yet"))

    def cancel(self, cid):
        return None

    def sells(self):
        return [c for c in self.calls if c[0] == "sell"]


class SpyQuoteFills(QuoteFills):
    def __init__(self, now):
        super().__init__(now)
        self.sold: list[str] = []

    def sell(self, cid, symbol, qty, quote):
        self.sold.append(cid)
        return super().sell(cid, symbol, qty, quote)


class AgedQuotes:
    """The demo market, except that the quotes of chosen symbols are `age` old (a stalled feed)."""
    def __init__(self, data, age=timedelta(minutes=10)):
        self.data, self.age, self.stale = data, age, set()

    def get_snapshots(self, symbols):
        out = self.data.get_snapshots(symbols)
        for sym in self.stale & set(out):
            sn = out[sym]
            if sn.quote is not None:
                out[sym] = dataclasses.replace(sn, quote=dataclasses.replace(sn.quote, timestamp=sn.quote.timestamp - self.age))
        return out

    def __getattr__(self, name):
        return getattr(self.data, name)


def answers(rig) -> dict:
    return {"stockpilot-semis": pick("NVDA", prev_close(rig, "NVDA") * 1.04), "stockpilot-banks": PASS,
            "stockpilot-airlines": PASS, LEAD_SESSION_ID: lead_buy("NVDA")}


def nvda(rig) -> dict:
    return rig.db.query_one("SELECT * FROM sector_positions WHERE day=? AND symbol='NVDA'", (DAY.isoformat(),))


def to_the_trade(rig, until=(9, 32)) -> None:
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, *until))


def only_the_close_out_sells(rig) -> None:
    """Stops and targets out of reach, so the only sale is the close-out at 15:50 (deterministic timing)."""
    rig.db.execute("UPDATE sector_positions SET stop_price=0.0001, target_price=1e9 WHERE day=?", (DAY.isoformat(),))


def step(rig, seconds=2.0) -> None:
    rig.clock.advance(seconds)
    rig.engine.step()


# ------------------------------------------------------------------------------------------------ 1. partial exits
def test_partial_sale_keeps_the_rest_and_sells_it_under_a_new_order_id(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    acct = FakePaperAccount("PA-ONE", rig.clock.now)
    attach(rig, fake, fills_factory=lambda: acct)
    fake.answers = answers(rig)
    to_the_trade(rig)
    p = nvda(rig)
    assert p["status"] == "open" and p["fills_kind"] == "alpaca_paper" and p["fills_account"] == "PA-ONE"
    only_the_close_out_sells(rig)
    acct.sell_script = ["partial", "fill"]
    qty = p["qty"]

    advance(rig, et(DAY, 15, 50), step=60)                       # the close-out sale goes out...
    p = nvda(rig)
    assert p["status"] == "pending_exit" and p["exit_client_id"].endswith("-out")
    step(rig)                                                      # ...only half of it fills, the rest is canceled
    p = nvda(rig)
    assert p["status"] == "open", "a partly filled sale must not close the position"
    assert p["exit_qty"] == pytest.approx(qty / 2) and "partly sold" in p["note"]
    desk = rig.engine.sectors
    held_cost = (qty - p["exit_qty"]) * p["entry_price"]
    assert desk.cash() == pytest.approx(desk.equity() - held_cost)      # cash sees the sold half, not the held half
    step(rig)                                                      # the rest is sold under a NEW client order id
    p = nvda(rig)
    sells = acct.sells()
    assert [c[1] for c in sells] == [p["entry_client_id"][:-3] + "-out", p["entry_client_id"][:-3] + "-out2"]
    assert sells[1][3] == pytest.approx(qty / 2)                   # only what was still held
    assert p["status"] == "closed" and p["exit_qty"] == pytest.approx(qty)
    c = rig.engine.costs
    first, second = (acct.orders[s[1]] for s in sells)
    assert p["exit_value"] == pytest.approx(first.price * first.qty + second.price * second.qty)
    assert p["exit_price"] == pytest.approx(p["exit_value"] / qty)
    assert p["fees"] == pytest.approx(c.buy_fees(qty) + c.sell_fees(first.price * first.qty, first.qty)
                                      + c.sell_fees(second.price * second.qty, second.qty))
    assert p["realized_pnl"] == pytest.approx(p["exit_value"] - p["entry_price"] * qty - p["fees"])
    advance(rig, et(DAY, 16, 1), step=60)
    res = json.loads(day_row(rig)["result_json"])
    assert res["trading_usd"] == pytest.approx(p["realized_pnl"])
    assert res["gross_usd"] == pytest.approx(p["exit_value"] - p["entry_price"] * qty)


# ------------------------------------------------------------------------------------------------ 2. restarts
def test_restart_never_moves_a_paper_account_position_to_another_method_or_account(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    acct = FakePaperAccount("PA-ONE", rig.clock.now)
    attach(rig, fake, fills_factory=lambda: acct)
    fake.answers = answers(rig)
    to_the_trade(rig)
    only_the_close_out_sells(rig)
    assert nvda(rig)["fills_account"] == "PA-ONE"

    # restart after the second account's keys were removed: only simulated fills are offered now
    spy = SpyQuoteFills(rig.clock.now)
    attach(rig, fake, fills_factory=lambda: spy).resume()
    advance(rig, et(DAY, 15, 52), step=60)
    p = nvda(rig)
    assert p["status"] == "open" and spy.sold == [] and acct.sells() == []
    assert "waiting" in p["note"] and "PA-ONE" in p["note"]

    # restart with a DIFFERENT paper account's keys: still never traded there
    other = FakePaperAccount("PA-TWO", rig.clock.now)
    attach(rig, fake, fills_factory=lambda: other).resume()
    advance(rig, et(DAY, 15, 54), step=30)
    assert nvda(rig)["status"] == "open" and other.calls == [] and acct.sells() == []

    # its own account is back: sold there, exactly once
    attach(rig, fake, fills_factory=lambda: acct).resume()
    advance(rig, et(DAY, 15, 56), step=30)
    p = nvda(rig)
    assert p["status"] == "closed" and len(acct.sells()) == 1 and other.calls == [] and spy.sold == []


def test_restart_never_moves_a_simulated_position_to_a_paper_account(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)                                    # simulated fills at the open
    fake.answers = answers(rig)
    to_the_trade(rig)
    only_the_close_out_sells(rig)
    assert nvda(rig)["fills_kind"] == "simulated"
    acct = FakePaperAccount("PA-ONE", rig.clock.now)               # a paper account was added later in the day
    attach(rig, fake, fills_factory=lambda: acct).resume()
    advance(rig, et(DAY, 15, 52), step=60)
    p = nvda(rig)
    assert p["status"] == "closed" and acct.calls == []           # sold at the simulated quote, never on Alpaca


# ------------------------------------------------------------------------------------------------ 3. fresh quotes
def test_fills_and_comparisons_use_fresh_quotes_only(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    aged = AgedQuotes(rig.data)
    attach(rig, fake, data=aged)
    fake.answers = answers(rig)
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    aged.stale = {"NVDA", "AMD"}                                   # the feed stalls for two semis before the open
    advance(rig, et(DAY, 9, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 34))
    p = nvda(rig)
    assert "NOT AVAILABLE" in fake.user_text(LEAD_SESSION_ID)     # the lead is told the quote isn't usable
    assert p["status"] == "pending_entry" and "old" in p["note"]  # never filled at a 10-minute-old quote
    dq = json.loads(day_row(rig)["decision_quotes"])
    assert dq["NVDA"]["fresh"] is False and dq["AMD"]["fresh"] is False and dq["JPM"]["fresh"] is True

    aged.stale = set()                                             # quotes are live again
    fresh_from = rig.clock.now()
    advance(rig, et(DAY, 9, 36))
    p = nvda(rig)
    assert p["status"] == "open" and from_iso(p["entry_quote_time"]) >= fresh_from - timedelta(seconds=1)
    only_the_close_out_sells(rig)

    advance(rig, et(DAY, 15, 49))
    aged.stale = {"NVDA"}                                          # stalls again at the close-out
    advance(rig, et(DAY, 15, 52), step=30)
    p = nvda(rig)
    assert p["status"] == "open" and "waiting" in p["note"]        # a simulated sale waits for a fresh quote
    assert day_row(rig)["exit_quotes"] is None                     # comparison prices wait too
    aged.stale = set()
    back = rig.clock.now()
    advance(rig, et(DAY, 15, 53), step=10)
    p = nvda(rig)
    assert p["status"] == "closed" and from_iso(p["exit_time"]) >= back
    assert from_iso(day_row(rig)["exit_quotes_at"]) >= back

    advance(rig, et(DAY, 16, 1), step=60)
    res = json.loads(day_row(rig)["result_json"])
    assert res["stale_quotes"] == ["AMD", "NVDA"]                  # stale at the decision: left out of the scores
    assert res["baseline_usd"] is None                             # the semis comparison would need AMD and NVDA
    semis = rig.db.query_one("SELECT * FROM sector_briefs WHERE day=? AND desk='semis'", (DAY.isoformat(),))
    assert semis["shadow_pct"] is None and semis["basket_pct"] is not None   # basket from the two fresh names


# ------------------------------------------------------------------------------------------------ 4. lead deadline
def test_lead_answer_after_its_deadline_is_never_traded_even_before_the_engine_looks(tmp_path):
    fake = SectorStarNet()
    rig = build(tmp_path, fake)
    fake.answers = answers(rig)
    fake.gates[LEAD_SESSION_ID] = threading.Event()
    advance(rig, et(DAY, 8, 31)); rig.engine.sectors.wait_idle()
    advance(rig, et(DAY, 9, 30, 10), step=10)
    row = day_row(rig)
    assert row["lead_status"] == "sent" and from_iso(row["lead_by_at"]) == et(DAY, 9, 50)
    # 21 minutes pass with no engine step (laptop busy or asleep, or the replay right after a restart) ...
    rig.clock.advance(21 * 60)
    fake.gates[LEAD_SESSION_ID].set()                              # ... and THEN the answer arrives
    rig.engine.sectors.wait_idle()
    row = day_row(rig)
    assert row["lead_status"] == "late" and "after the 09:50:00 deadline" in row["lead_note"]
    assert from_iso(row["lead_received_at"]) > from_iso(row["lead_by_at"])
    advance(rig, et(DAY, 10, 0))
    assert rig.db.query("SELECT * FROM sector_positions") == []
    assert json.loads(row["decision_json"])["buys"]                # kept for the record

    # a late answer that 1.4.0 had already recorded as 'answered' is not executed either
    rig.db.execute("UPDATE sector_days SET lead_status='answered', decided_at=? WHERE day=?",
                   ("2026-12-01T14:55:00+00:00", DAY.isoformat()))
    advance(rig, et(DAY, 10, 2))
    assert day_row(rig)["lead_status"] == "late" and rig.db.query("SELECT * FROM sector_positions") == []


# ------------------------------------------------------------------------------------------------ upgrade
def test_a_1_4_0_database_gets_the_new_columns_in_place(tmp_path):
    db = Database(tmp_path / "old.db", "paper")
    old = SCHEMA_SQL
    for col in ("fills_account TEXT,\n", "  lead_by_at TEXT, lead_received_at TEXT,\n", ", exit_quote_time TEXT",
                "  exit_qty REAL NOT NULL DEFAULT 0, exit_value REAL NOT NULL DEFAULT 0, exit_attempts INTEGER NOT NULL DEFAULT 0,\n",
                "  fills_account TEXT,\n"):
        old = old.replace(col, "")
    with db._lock:
        db._conn.executescript(old)
    db.execute("INSERT INTO sector_days(day, created_at, status) VALUES('2026-12-01', 'x', 'closed')")
    ensure_schema(db)
    cols = {r["name"] for r in db.query("PRAGMA table_info(sector_positions)")}
    assert {"fills_account", "exit_qty", "exit_value", "exit_attempts", "exit_quote_time"} <= cols
    assert {"lead_by_at", "lead_received_at", "fills_account"} <= {r["name"] for r in db.query("PRAGMA table_info(sector_days)")}
    assert db.scalar("SELECT status FROM sector_days WHERE day='2026-12-01'") == "closed"   # rows kept
