"""The daily trend trader's rules, shared by the cloud runner (research/daily-trader/daily_trader.py) and the app's
Overview card. Fixed in advance on 2026-12-17; judged after 60 trading days (2027-03-17). Paper account only.

  - Universe: SPY, QQQ, IWM, EFA, TLT, GLD.
  - An ETF is in trend while its latest price is above the average of its last 100 daily closes.
  - Target: equal weight across the in-trend ETFs, 95% of equity in total; nothing in trend = cash.
  - Trade only on a signal flip or when a holding drifts more than 25% (relative) from its target.
  - Benchmark: VOO bought and held from the first run with the same equity."""
from __future__ import annotations

from typing import Optional

UNIVERSE = ["SPY", "QQQ", "IWM", "EFA", "TLT", "GLD"]
NAMES = {"SPY": "US large caps", "QQQ": "Nasdaq-100", "IWM": "US small caps", "EFA": "international stocks",
         "TLT": "long Treasuries", "GLD": "gold", "VOO": "S&P 500 (benchmark)"}
BENCH = "VOO"
SMA_DAYS = 100
INVESTED = 0.95
DRIFT = 0.25
RUN_TIME_ET = "3:41 PM"
REVIEW_DATE = "2027-03-17"
# the cloud runner's first run (research/daily-trader/state.json) and the paper account it trades
START = {"date": "2026-12-17", "equity": 100000.03, "voo_price": 654.61, "account_last4": "SJ2T"}


def signal_rows(closes: dict[str, list[float]], last: dict[str, float]) -> list[dict]:
    """One row per ETF (and the benchmark): price, 100-day average, distance from it, 20-day move, in trend."""
    rows = []
    for s in UNIVERSE + [BENCH]:
        c, px = closes.get(s) or [], last.get(s)
        if px is None or len(c) < SMA_DAYS:
            rows.append({"symbol": s, "name": NAMES[s], "price": px, "sma100": None, "vsSma": None,
                         "mom20": None, "inTrend": False, "known": False})
            continue
        sma = sum(c[-SMA_DAYS:]) / SMA_DAYS
        rows.append({"symbol": s, "name": NAMES[s], "price": px, "sma100": sma, "vsSma": px / sma - 1,
                     "mom20": px / c[-21] - 1 if len(c) >= 21 else None,
                     "inTrend": s != BENCH and px > sma, "known": True})
    return rows


def targets(rows: list[dict], equity: float) -> dict[str, float]:
    in_trend = [r["symbol"] for r in rows if r["inTrend"]]
    return {s: (equity * INVESTED / len(in_trend) if s in in_trend else 0.0) for s in UNIVERSE}


def orders(target: dict[str, float], held: dict[str, float]) -> list[tuple[str, str, float, str]]:
    """(symbol, side, dollars, why), sales first. Only signal flips and drift beyond DRIFT trade."""
    out = []
    for s in UNIVERSE:
        have, want = held.get(s, 0.0), target[s]
        flip = (have > 1) != (want > 0)
        drift = want > 0 and abs(have - want) / want > DRIFT
        if (flip or drift) and abs(want - have) >= 1:
            out.append((s, "sell" if want < have else "buy", round(abs(want - have), 2),
                        "signal flip" if flip else f"drift {abs(have - want) / want:.0%}"))
    out.sort(key=lambda o: o[1] != "sell")
    return out


def benchmark_equity(voo_now: Optional[float]) -> Optional[float]:
    if not voo_now:
        return None
    return START["equity"] * voo_now / START["voo_price"]
