"""Daily trend trader: the shared rules (stockpilot/daily/trend.py), the app's read-only view, and its Overview card."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd

from stockpilot.daily import trend
from stockpilot.daily.view import DailySignals, daily_view


def series(start, step, n=120):
    return [start + step * i for i in range(n)]


def market(up=("SPY", "GLD")):
    """Closes rising for the symbols in `up`, falling for the rest; latest price = last close."""
    closes = {s: (series(100, 0.5) if s in up else series(160, -0.5)) for s in trend.UNIVERSE + [trend.BENCH]}
    return closes, {s: c[-1] for s, c in closes.items()}


def test_trend_is_price_above_the_100_day_average_and_benchmark_is_never_held():
    rows = trend.signal_rows(*market(up=("SPY", "GLD", "VOO")))
    by = {r["symbol"]: r for r in rows}
    assert [r["symbol"] for r in rows if r["inTrend"]] == ["SPY", "GLD"]
    assert by["VOO"]["inTrend"] is False                     # the benchmark is only a comparison
    assert abs(by["SPY"]["sma100"] - sum(series(100, 0.5)[-100:]) / 100) < 1e-9
    assert by["SPY"]["vsSma"] > 0 > by["QQQ"]["vsSma"]


def test_equal_weight_95_percent_across_in_trend_and_cash_when_nothing_is():
    rows = trend.signal_rows(*market())
    t = trend.targets(rows, 100_000)
    assert t["SPY"] == t["GLD"] == 47_500 and t["QQQ"] == 0
    assert all(v == 0 for v in trend.targets(trend.signal_rows(*market(up=())), 100_000).values())


def test_trades_only_on_a_flip_or_large_drift_and_sells_first():
    target = {s: 0.0 for s in trend.UNIVERSE} | {"SPY": 47_500.0, "GLD": 47_500.0}
    # held QQQ (now out of trend) and SPY within 25% of target; GLD not held yet
    o = trend.orders(target, {"QQQ": 30_000.0, "SPY": 40_000.0})
    assert o[0][:2] == ("QQQ", "sell") and o[0][3] == "signal flip"
    assert ("GLD", "buy", 47_500.0, "signal flip") in o
    assert not any(s == "SPY" for s, *_ in o)                # 16% drift: no trade
    assert trend.orders(target, {"SPY": 30_000.0, "GLD": 47_500.0}) == [("SPY", "buy", 17_500.0, "drift 37%")]


def test_missing_history_is_never_in_trend():
    closes, last = market()
    closes["SPY"] = closes["SPY"][-50:]                      # fewer than 100 closes
    r = next(r for r in trend.signal_rows(closes, last) if r["symbol"] == "SPY")
    assert r["known"] is False and r["inTrend"] is False


class FakeData:
    def __init__(self, closes, last):
        self.closes, self.last, self.calls = closes, last, 0

    def get_daily_bars(self, symbols, start, end, adjusted=False):
        self.calls += 1
        return {s: pd.DataFrame({"close": self.closes[s]}) for s in symbols}

    def get_snapshots(self, symbols):
        return {s: SimpleNamespace(price=self.last[s]) for s in symbols}


def test_view_shows_the_rule_holdings_and_the_account_against_voo():
    closes, last = market()
    data = FakeData(closes, last)
    sig = DailySignals(lambda: data, now=lambda: datetime(2026, 12, 18, 16, tzinfo=timezone.utc))
    sig.poke(background=False)
    sig.poke(background=False)
    assert data.calls == 1                                   # cached: at most one fetch per 10 minutes
    acct = SimpleNamespace(equity=101_000.0, account_number="PA3XYZSJ2T")
    pos = {"SPY": SimpleNamespace(market_value=47_000.0), "AAPL": SimpleNamespace(market_value=500.0)}
    v = daily_view("paper", sig, acct, pos)
    assert v["headline"] == "holding SPY"
    assert "SPY, GLD" in v["detail"] and trend.RUN_TIME_ET in v["detail"]
    assert v["warning"] == ""
    spy = next(r for r in v["rows"] if r["symbol"] == "SPY")
    assert spy["held"] == 47_000.0 and abs(spy["target"] - 101_000 * 0.95 / 2) < 1e-6
    assert not any(r["symbol"] == "AAPL" for r in v["rows"])  # only the trader's ETFs
    bench = trend.START["equity"] * last["VOO"] / trend.START["voo_price"]
    assert abs(v["benchmark"] - bench) < 1e-6 and abs(v["vsBenchmark"] - (101_000 - bench)) < 1e-6


def test_view_warns_when_the_app_uses_another_paper_account_and_is_absent_outside_paper():
    closes, last = market(up=())
    sig = DailySignals(lambda: FakeData(closes, last))
    sig.poke(background=False)
    v = daily_view("paper", sig, SimpleNamespace(equity=5_000.0, account_number="PA9OTHER1"), {})
    assert "…HER1" in v["warning"] and trend.START["account_last4"] in v["warning"]
    assert v["headline"] == "holding cash" and "stays in cash" in v["detail"]
    assert daily_view("demo", sig, None, {})["available"] is False
    down = DailySignals(lambda: None)
    down.poke(background=False)
    w = daily_view("paper", down, None, {})
    assert w["headline"] == "waiting for prices" and "no market data" in w["detail"]


def test_overview_card_renders_a_full_view_without_qml_warnings():
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    from stockpilot import paths
    from stockpilot.ui.app import _load_fonts
    from stockpilot.ui.charts import LineChart  # noqa: F401  (registers the SpCharts QML module)

    QQuickStyle.setStyle("Basic")
    QApplication.instance() or QApplication([])
    _load_fonts()
    closes, last = market()
    sig = DailySignals(lambda: FakeData(closes, last))
    sig.poke(background=False)
    v = daily_view("paper", sig, SimpleNamespace(equity=100_500.0, account_number="PA0000SJ2T"),
                   {"SPY": SimpleNamespace(market_value=47_000.0)})
    eng = QQmlEngine()
    eng.addImportPath(str(paths.qml_dir()))
    warnings = []
    eng.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    comp = QQmlComponent(eng, QUrl.fromLocalFile(str(paths.qml_dir() / "pages" / "DailyTraderPanel.qml")))
    obj = comp.createWithInitialProperties({"v": v, "width": 1100})
    assert obj is not None, comp.errorString()
    loop = QEventLoop()
    QTimer.singleShot(200, loop.quit)
    loop.exec()
    assert obj.property("implicitHeight") > 200
    assert warnings == [], "\n".join(warnings)
