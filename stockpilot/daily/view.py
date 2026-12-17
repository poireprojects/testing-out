"""The Overview card's read-only view of the daily trend trader.

The trading itself runs in the cloud once a day (research/daily-trader). The app never places its orders: it shows
what the rule says right now from the app's own market data, what the paper account holds of the six ETFs, and the
account against VOO bought and held since the first run."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from . import trend

log = logging.getLogger(__name__)
REFRESH_S = 600.0


class DailySignals:
    """Fetches the six ETFs' (and VOO's) daily closes and latest prices on a background thread, at most every
    REFRESH_S seconds, so the interface never waits on the network."""

    def __init__(self, data_fn: Callable[[], Any], now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.data_fn, self.now = data_fn, now
        self.rows: list[dict] = []
        self.fetched_at: Optional[datetime] = None
        self.error = ""
        self._last_try = 0.0
        self._busy = False
        self._lock = threading.Lock()

    def poke(self, background: bool = True) -> None:
        with self._lock:
            if self._busy or time.monotonic() - self._last_try < REFRESH_S and self._last_try:
                return
            self._busy, self._last_try = True, time.monotonic()
        if background:
            threading.Thread(target=self._fetch, name="daily-trader-prices", daemon=True).start()
        else:
            self._fetch()

    def _fetch(self) -> None:
        try:
            data = self.data_fn()
            if data is None:
                raise RuntimeError("no market data connection")
            syms = trend.UNIVERSE + [trend.BENCH]
            end = self.now()
            bars = data.get_daily_bars(syms, end - timedelta(days=200), end)
            closes = {s: [float(x) for x in df["close"].tolist()] for s, df in (bars or {}).items() if df is not None}
            snaps = data.get_snapshots(syms)
            last = {s: float(sn.price) for s, sn in (snaps or {}).items() if sn is not None and sn.price}
            for s in syms:   # without a live price, use the last close
                if s not in last and closes.get(s):
                    last[s] = closes[s][-1]
            self.rows = trend.signal_rows(closes, last)
            self.fetched_at = end
            self.error = ""
        except Exception as exc:
            log.warning("daily trader prices unavailable: %s", exc)
            self.error = str(exc)[:200]
        finally:
            with self._lock:
                self._busy = False


def daily_view(mode: str, signals: Optional[DailySignals], account: Any, positions: dict) -> dict:
    v: dict = {"available": mode == "paper", "runTime": trend.RUN_TIME_ET, "reviewDate": trend.REVIEW_DATE,
               "startDate": trend.START["date"], "rows": [], "headline": "", "detail": "", "warning": ""}
    if mode != "paper":
        v["headline"] = "the daily trader runs on the paper account only"
        return v
    rows = list(signals.rows) if signals else []
    held = {s: float(getattr(p, "market_value", 0.0) or 0.0) for s, p in (positions or {}).items()
            if s in trend.UNIVERSE}
    equity = float(getattr(account, "equity", 0.0) or 0.0) if account is not None else 0.0
    acct = str(getattr(account, "account_number", "") or "") if account is not None else ""
    if acct and not acct.endswith(trend.START["account_last4"]):
        v["warning"] = (f"this app is connected to paper account …{acct[-4:]}; the daily trader trades …"
                        f"{trend.START['account_last4']}, so the holdings and equity below are not the trader's")
    tgt = trend.targets(rows, equity) if rows and equity else {}
    for r in rows:
        r = dict(r)
        r["held"] = held.get(r["symbol"], 0.0) if r["symbol"] != trend.BENCH else None
        r["target"] = tgt.get(r["symbol"]) if r["symbol"] != trend.BENCH else None
        v["rows"].append(r)
    in_trend = [r["symbol"] for r in rows if r["inTrend"]]
    holding = [s for s in trend.UNIVERSE if held.get(s, 0) > 1]
    if not rows:
        v["headline"] = "waiting for prices"
        v["detail"] = signals.error if signals and signals.error else "the six ETFs' prices are loading"
    else:
        v["headline"] = ("holding " + ", ".join(holding)) if holding else "holding cash"
        v["detail"] = (("right now the rule wants " + ", ".join(in_trend) if in_trend
                        else "right now no ETF is above its 100-day average, so the rule stays in cash")
                       + f"; it decides each weekday at {trend.RUN_TIME_ET} New York time")
    voo = next((r for r in rows if r["symbol"] == trend.BENCH), None)
    bench = trend.benchmark_equity(voo["price"] if voo else None)
    v["equity"] = equity or None
    v["benchmark"] = bench
    v["vsBenchmark"] = (equity - bench) if equity and bench else None
    v["pnl"] = (equity - trend.START["equity"]) if equity else None
    v["fetchedAt"] = signals.fetched_at.isoformat() if signals and signals.fetched_at else ""
    return v
