"""Quick look: the generic 15-minute opening-range breakout (and its "inverse" fade) on NQ futures.

NOT TheTradingChamp's exact rules (their transcripts could not be read). These are the textbook versions of the
setups his video titles name, so the result says whether the plain idea has an edge in recent NQ data, nothing more.

Data: Yahoo Finance NQ=F (front-month continuous), 5-minute bars, the last 60 days (Yahoo's limit). ~40 sessions is
a small sample: treat the output as a sanity check, not evidence.

Rules (one trade per day, New York time):
  opening range (OR) = high/low of 9:30-9:45.
  ORB:     first 5-min close above the OR high (long) or below the OR low (short) between 9:45 and 11:00;
           enter at that bar's close; stop at the other side of the OR; target = R x the risk; else exit 15:55.
  Inverse: a 5-min close outside the OR followed (before 11:00) by a close back inside; enter the opposite way at
           that close; stop at the breakout's extreme; target = the other side of the OR; else exit 15:55.
  If a bar touches both stop and target, the stop is assumed first. Costs: 1 tick slippage per side plus $1.24 per
  round turn on one MNQ ($2/point) = 0.5 + 0.62 = 1.12 points per trade.
Usage: python orb_nq_check.py [cached.json]"""
import json
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, time, timezone
from statistics import mean, pstdev
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
COST = 1.12

if len(sys.argv) > 1:
    raw = json.load(open(sys.argv[1]))
else:
    req = urllib.request.Request("https://query1.finance.yahoo.com/v8/finance/chart/NQ=F?interval=5m&range=60d",
                                 headers={"User-Agent": "Mozilla/5.0"})
    raw = json.load(urllib.request.urlopen(req, timeout=30))
r = raw["chart"]["result"][0]
q = r["indicators"]["quote"][0]
days = defaultdict(list)
for i, ts in enumerate(r["timestamp"]):
    o, h, lo, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
    if None in (o, h, lo, c):
        continue
    t = datetime.fromtimestamp(ts, timezone.utc).astimezone(ET)
    if time(9, 30) <= t.time() < time(16, 0) and t.weekday() < 5:
        days[t.date()].append((t.time(), o, h, lo, c))


def walk(bars, side, entry, stop, target):
    for tm, o, h, lo, c in bars:
        if tm >= time(15, 55):
            return (c - entry) * side, "time"
        if (side > 0 and lo <= stop) or (side < 0 and h >= stop):
            return (stop - entry) * side, "stop"
        if (side > 0 and h >= target) or (side < 0 and lo <= target):
            return (target - entry) * side, "target"
    return (bars[-1][4] - entry) * side, "time"


def orb(bars, rr):
    rng = [b for b in bars if b[0] < time(9, 45)]
    if len(rng) < 3:
        return None
    hi, lo = max(b[2] for b in rng), min(b[3] for b in rng)
    after = [b for b in bars if b[0] >= time(9, 45)]
    for k, (tm, o, h, l_, c) in enumerate(after):
        if tm >= time(11, 0):
            return None
        if c > hi or c < lo:
            side = 1 if c > hi else -1
            stop = lo if side > 0 else hi
            risk = abs(c - stop)
            pts, how = walk(after[k + 1:], side, c, stop, c + side * rr * risk)
            return pts, risk, how
    return None


def inverse(bars):
    rng = [b for b in bars if b[0] < time(9, 45)]
    if len(rng) < 3:
        return None
    hi, lo = max(b[2] for b in rng), min(b[3] for b in rng)
    after = [b for b in bars if b[0] >= time(9, 45)]
    broke, extreme = 0, None
    for k, (tm, o, h, l_, c) in enumerate(after):
        if tm >= time(11, 0):
            return None
        if not broke and (c > hi or c < lo):
            broke = 1 if c > hi else -1
            extreme = h if broke > 0 else l_
            continue
        if broke:
            extreme = max(extreme, h) if broke > 0 else min(extreme, l_)
            if lo <= c <= hi:
                side = -broke
                target = lo if side < 0 else hi
                pts, how = walk(after[k + 1:], side, c, extreme, target)
                return pts, abs(c - extreme), how
    return None


def report(name, trades):
    if not trades:
        print(f"{name:24s} no trades")
        return
    gross = [t[0] for t in trades]
    net = [g - COST for g in gross]
    wins = sum(1 for n in net if n > 0)
    se = pstdev(net) / len(net) ** 0.5 if len(net) > 1 else 0
    print(f"{name:24s} trades {len(net):3d}  win rate {wins / len(net):5.1%}  avg gross {mean(gross):+7.2f} pt  "
          f"avg net {mean(net):+7.2f} pt (±{1.645 * se:5.2f} 90%)  total net {sum(net):+8.1f} pt "
          f"= ${sum(net) * 2:+,.0f} on 1 MNQ")


sessions = sorted(d for d, b in days.items() if len(b) >= 70)
print(f"NQ=F 5-min, {len(sessions)} full sessions {sessions[0]} .. {sessions[-1]}; cost {COST} pt/trade\n")
for rr in (1.0, 2.0):
    report(f"15-min ORB, target {rr:.0f}R", [x for x in (orb(days[d], rr) for d in sessions) if x])
report("inverse ORB (fade)", [x for x in (inverse(days[d]) for d in sessions) if x])
base = [(days[d][-1][4] - [b for b in days[d] if b[0] >= time(9, 45)][0][1], 0, "") for d in sessions]
report("baseline: long 9:45-close", base)
