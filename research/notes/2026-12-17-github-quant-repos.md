# Popular quant-strategy repos on GitHub: what they're worth to StockPilot (2026-12-17)

The most-starred results for "quant trading strategy", read from shallow clones.

| Repo | Stars | What it is | Verdict |
|---|---:|---|---|
| paperswithbacktest/awesome-systematic-trading | 16.6k | Curated list of libraries and books, plus published-paper strategies re-run over their full history | **Useful, mainly for its replication numbers** |
| OpenByteInc/QuantDinger | 14.5k | Self-hosted "agentic trading OS": AI research, Python strategies, backtest, paper, live | A platform like StockPilot, not a strategy. Nothing to adopt |
| je-suis-tm/quant-trading | 11.5k | 12 indicator scripts (MACD, RSI, Bollinger, Heikin-Ashi, London breakout, Dual Thrust, pairs, …) | **Teaching code. None of the 12 backtest scripts models fees or slippage, and none uses a holdout** |

## The numbers that matter (from awesome-systematic-trading's README)

The maintainers re-ran 4,843 published strategies over each one's own history:
- The median result is a **Sharpe of 0.37**, and only **48%** clear t = 1.96. Half of the published record can't be
  told apart from zero.
- Proving a Sharpe of 0.4 takes about `(1.96/0.4)² ≈ 24` years of data.
- The median strategy has a **beta of +0.17** to the S&P 500. Removing it leaves an information ratio of about
  **0.21**, so part of the "edge" is just market exposure.
- They found no measurable decay after publication.

## What this means for StockPilot

- It agrees with what StockPilot already found. 13 pre-registered intraday and daily hypotheses failed after costs,
  including ORB, momentum and VWAP, which are the same family as the indicator scripts above.
- A copied strategy needs the same test as anything else: rules written down first, real costs, a held-out period,
  and a comparison with simply holding SPY.
- If anything from that catalogue is worth testing, it is the **slow, low-turnover, well-replicated** kind (trend
  following, post-earnings drift, multi-asset momentum). Costs hurt those least. Expect a small edge that needs
  years to confirm, not $1,000/day.
