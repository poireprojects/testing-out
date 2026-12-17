# Daily trader (Alpaca paper account)

Started 2026-12-17. One decision a day, made by fixed rules, on the Alpaca **paper** account only. The script
refuses any account whose number doesn't start with "PA".

## The rules (fixed in advance)

- **Universe:** SPY, QQQ, IWM, EFA, TLT, GLD (US large caps, Nasdaq-100, US small caps, international stocks,
  long Treasuries, gold).
- **Trend test:** an ETF is held while its price is above its 100-day average. Holdings are equal weight across the
  ETFs in trend, with 95% of equity invested in total. Nothing in trend means all cash.
- **Trading:** only when a signal flips or a holding drifts more than 25% from its target.
- **Benchmark:** VOO bought and held from day 1 with the same starting equity.

Why this one: it was the closest near-miss in StockPilot's research (P2-H5, SPY trend filter: +0.06%/day on held-out
data, p = 0.12). Trend following is also one of the most-replicated published strategies, and it trades rarely, so
costs stay low.

## When it is judged

**After 60 trading days (around 2027-03-17).** It passes if, after costs, it either beats VOO or comes within 2% of
VOO with a maximum drawdown at least a third smaller. Only then is real money considered, and that takes the user's
explicit decision.

## Running

A scheduled task runs `daily_trader.py --trade` every weekday at 3:41 PM New York time. The same session adds a short
market note to the day's journal and pushes `journal/`, `ledger.csv` and `state.json` to this branch. The market note
is commentary only; the rules make every decision.

## In the app

Since StockPilot 1.5.0, the Overview page in paper mode has a "daily trader" card. It shows the six ETFs against
their 100-day averages, what the paper account holds, and the account against VOO. It reads the same rules
(`stockpilot/daily/trend.py`) and never places orders itself.
