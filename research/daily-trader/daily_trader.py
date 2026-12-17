"""Daily trend trader: once a day, on the Alpaca PAPER account only.

Rules (fixed in advance; see README.md):
  - Universe: SPY (US large caps), QQQ (Nasdaq-100), IWM (US small caps), EFA (developed ex-US), TLT (long Treasuries),
    GLD (gold).
  - An ETF is "in trend" when its latest price is above its 100-day simple moving average of daily closes.
  - Target: equal weight across the in-trend ETFs, 95% of equity in total; the rest is cash. Nothing in trend = cash.
  - Trade only when a signal flips or a holding drifts more than 25% (relative) from its target, so costs stay low.
  - Sales go first, then buys. Market DAY orders in dollars (fractional). One run per day: the client order ids are
    fixed per day, so a second run the same day never doubles an order.
  - Benchmark: VOO bought and held from the first run, at the same moment.

Prices: Yahoo Finance daily closes plus the latest price (Alpaca's market-data key is not set up in this environment).
Orders and positions: Alpaca paper API, with keys supplied by the environment's network secrets.

Usage: daily_trader.py [--trade]      without --trade it only prints and journals what it would do."""
import argparse
import csv
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UNIVERSE = ["SPY", "QQQ", "IWM", "EFA", "TLT", "GLD"]
BENCH = "VOO"
SMA_DAYS = 100
INVESTED = 0.95
DRIFT = 0.25
PAPER = "https://paper-api.alpaca.markets"
HERE = Path(__file__).resolve().parent
JOURNAL, LEDGER, STATE = HERE / "journal", HERE / "ledger.csv", HERE / "state.json"


def http(url, method="GET", body=None, alpaca=False):
    h = {"User-Agent": "Mozilla/5.0"}
    if alpaca:  # placeholders: the environment's network secrets replace them with the real paper keys
        h.update({"APCA-API-KEY-ID": "placeholder", "APCA-API-SECRET-KEY": "placeholder",
                  "Content-Type": "application/json"})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "_body": e.read().decode(errors="ignore")[:300]}


def history(sym):
    r = http(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1y")["chart"]["result"][0]
    closes = [c for c in r["indicators"]["quote"][0]["close"] if c is not None]
    last = float(r["meta"]["regularMarketPrice"])
    when = datetime.fromtimestamp(r["meta"]["regularMarketTime"], timezone.utc).astimezone(ET)
    return closes, last, when


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trade", action="store_true")
    a = ap.parse_args()
    now = datetime.now(ET)
    clock = http(f"{PAPER}/v2/clock", alpaca=True)
    acct = http(f"{PAPER}/v2/account", alpaca=True)
    if not str(acct.get("account_number", "")).startswith("PA"):
        sys.exit(f"refusing: not an Alpaca paper account ({str(acct)[:200]})")
    if not clock.get("is_open"):
        print(f"{now:%Y-%m-%d %H:%M} ET: market closed, nothing to do")
        return
    equity = float(acct["equity"])
    pos = {p["symbol"]: float(p["market_value"]) for p in http(f"{PAPER}/v2/positions", alpaca=True)}

    rows, in_trend = [], []
    for s in UNIVERSE + [BENCH]:
        closes, last, when = history(s)
        sma = sum(closes[-SMA_DAYS:]) / SMA_DAYS
        mom20 = last / closes[-21] - 1
        rows.append({"symbol": s, "price": last, "as_of": when.strftime("%H:%M"), "sma100": sma,
                     "vs_sma": last / sma - 1, "mom20": mom20})
        if s in UNIVERSE and last > sma:
            in_trend.append(s)
    target = {s: (equity * INVESTED / len(in_trend) if s in in_trend else 0.0) for s in UNIVERSE}

    orders = []
    for s in UNIVERSE:
        have, want = pos.get(s, 0.0), target[s]
        flip = (have > 1) != (want > 0)
        drift = want > 0 and abs(have - want) / want > DRIFT
        if (flip or drift) and abs(want - have) >= 1:
            orders.append((s, "sell" if want < have else "buy", round(abs(want - have), 2),
                           "signal flip" if flip else f"drift {abs(have - want) / want:.0%}"))
    orders.sort(key=lambda o: o[1] != "sell")

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if "start" not in state:
        voo = next(r for r in rows if r["symbol"] == BENCH)
        state["start"] = {"date": now.strftime("%Y-%m-%d"), "equity": equity, "voo_price": voo["price"]}
    voo_now = next(r for r in rows if r["symbol"] == BENCH)["price"]
    bench_equity = state["start"]["equity"] * voo_now / state["start"]["voo_price"]

    day = now.strftime("%Y-%m-%d")
    results = []
    for s, side, usd, why in orders:
        cid = f"dt-{now:%Y%m%d}-{s}-{side}"
        if a.trade:
            body = {"symbol": s, "side": side, "type": "market", "time_in_force": "day", "client_order_id": cid}
            if side == "sell" and target[s] == 0:
                r = http(f"{PAPER}/v2/positions/{s}", method="DELETE", alpaca=True)   # close it fully
            else:
                body["notional"] = f"{usd:.2f}"
                r = http(f"{PAPER}/v2/orders", method="POST", body=body, alpaca=True)
            results.append((s, side, usd, why, r.get("status") or r.get("_body", "")[:120]))
        else:
            results.append((s, side, usd, why, "dry run"))

    JOURNAL.mkdir(exist_ok=True)
    lines = [f"# Daily trader: {day} {now:%H:%M} ET ({'traded' if a.trade else 'dry run'})", "",
             f"Paper equity ${equity:,.2f} · VOO buy-and-hold from {state['start']['date']}: ${bench_equity:,.2f} "
             f"· difference ${equity - bench_equity:+,.2f}", "",
             "| ETF | price | 100-day avg | vs avg | 20-day move | in trend | target | held |",
             "|---|---:|---:|---:|---:|---|---:|---:|"]
    for r in rows:
        s = r["symbol"]
        lines.append(f"| {s} | {r['price']:.2f} ({r['as_of']}) | {r['sma100']:.2f} | {r['vs_sma']:+.1%} | "
                     f"{r['mom20']:+.1%} | {'yes' if s in in_trend else ('—' if s == BENCH else 'no')} | "
                     f"{'' if s == BENCH else f'${target[s]:,.0f}'} | {'' if s == BENCH else f'${pos.get(s, 0):,.0f}'} |")
    lines += ["", "**Orders:** " + ("none (no signal change, no large drift)" if not results else "")]
    lines += [f"- {side} {s} ${usd:,.2f} ({why}): {st}" for s, side, usd, why, st in results]
    lines += ["", "## Market note", "", "_(added by the daily session)_", ""]
    (JOURNAL / f"{day}.md").write_text("\n".join(lines))

    new = not LEDGER.exists()
    with LEDGER.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "time_et", "mode", "equity", "voo_benchmark", "in_trend", "orders"])
        w.writerow([day, now.strftime("%H:%M"), "trade" if a.trade else "dry", f"{equity:.2f}", f"{bench_equity:.2f}",
                    " ".join(in_trend), "; ".join(f"{sd} {s} {u:.0f}" for s, sd, u, _, _ in results)])
    if a.trade:
        STATE.write_text(json.dumps(state, indent=2))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
