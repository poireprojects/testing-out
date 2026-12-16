# TheTradingChamp (@thetradingchamp): public trading content

Scope: only what they publish about trading and their trading business. Nothing personal.

## Sources read

| Date read | Source | How |
|---|---|---|
| 2026-12-16 | Link-in-bio page `link.me/thetradingchamp` | Jina reader |
| 2026-12-16 | oasistradinggroup.com, his Whop pages (`whop.com/oasisalerts`), flowtopia.co | direct, after the hosts were allowed |
| 2026-12-16 | YouTube `@thetradingchamp`: titles of the 44 most recent videos (`yt-dlp --flat-playlist`) | Transcripts refused: YouTube asks cloud servers to sign in |

## Public profile (from the link page)

- Handle **@thetradingchamp**; the TikTok is **@tradewchamp**. The page claims "388K Total Followers" across
  Instagram, X/Twitter, YouTube and TikTok.
- **Products and groups:**
  - "Watch Me Live Trade Daily", which links to oasistradinggroup.com;
  - "MENTORSHIP GROUP", a paid product on Whop (`oasisalerts-highroller`);
  - a free Discord, `oasisalerts`.
- **Tools promoted:**
  - a "WAVE tool" (flowtopia.co, apparently options-flow data);
  - a trade journal (journali.io).
- **Prop-firm referral links:**
  - FundedNext (`?fpr=CHAMP`);
  - Tradeify (`?ref=CHAMP`);
  - Lucid Trading (`/ref/TheTradingChamp/`);
  - Apex Trader Funding (`/aff/go/thetradingchamp`);
  - a prop-firm comparison site, propchamps.net.
- **No performance claims** (win rate, P/L, returns) appear on the page.

## What this means for StockPilot

- **Main income is probably products and referrals.** The page is mostly a paid mentorship group, an alerts
  Discord, and affiliate links to prop firms. Prop firms earn largely from evaluation fees, so a referral link pays
  whether or not the referred trader succeeds. Treat any results they show as marketing until it is independently
  checked.
- **Market mismatch.** Apex, Tradeify and Lucid are futures prop firms, and the "WAVE" flow tool points to options
  flow. StockPilot trades US stocks through Alpaca, so a futures setup would need to be translated (for example to
  SPY/QQQ) before it can be tested, and the translation itself changes the result.
- **Next:** get transcripts of 2–3 videos where they explain their core setup. Write each setup as exact rules
  (instrument, timeframe, entry, stop, target, filters), pre-register a test, and backtest it with real costs against
  SPY, the same bar the project's 13 earlier hypotheses failed.

## What the channel teaches (from video titles)

Almost everything is one setup: the **opening-range breakout (ORB)**, day-traded on **NQ futures** (Nasdaq-100) in
prop-firm accounts. The variants are:
- the "15 Minute ORB";
- the "Inverse ORB" (fading a failed breakout);
- the "wORB Model";
- an "Entry Model EVERY MORNING".

Earlier videos covered options on SPY, QQQ and AAPL, Ripster EMA clouds, and supply and demand zones.

Claims made in titles. Each is unverified, with no statements or account records shown:
- "83% Win Rate" (`7gdt_i3W_Lo`);
- "Made Me $250,000" (`eTSBQZu7f6s`);
- "$200,000 This Year" (`siflkhbkKBQ`);
- "$21,000/Week Daytrading Futures" (`4cRSAsXVzVY`);
- "+$30,000 /month" (`8jFsOXDwGrg`);
- "90% WINRATE ($1,000 per day)" (`VwXM2IIECM4`);
- "$16,000/week" (`t6vo6JH5Weo`);
- "I FULL PORTED 20 FUNDED ACCOUNTS" (`HZp6ZmXHoPo`).

The videos to transcribe for exact rules:
- `HJNY3SkjkUw` "Learn My Famous ORB Trading Strategy in Under 10 Minutes";
- `fj7E8ksHCQA` "How to ACTUALLY TRADE the 15 Minute ORB";
- `oteMJ3MaGg4` / `FteoZIzROEw` (Inverse ORB);
- `2NI75pnodOI` (wORB);
- `7gdt_i3W_Lo` (morning entry model).

## How he runs it (from his group's site, 2026-12-16)

- **What he trades:** "Futures, mainly ES (S&P 500) and NQ (Nasdaq)", described as "a rules-based way to trade ES and
  NQ futures". The site says he lost $20,000 in his first month before building it.
- **The routine:**
  - before the open, key levels are marked on a 5-minute NQ chart (prior-day high and low, support and resistance);
  - at 9:30 AM ET he and his co-owner Britt trade live on stream, posting each entry, stop and target as a Discord
    alert;
  - stops are moved to break-even as a trade works.

  The example alert on the site reads "NQ: opening range". This matches the video titles: an opening-range model at
  the open, managed by hand.
- **Options-flow input:** the WAVE tool he promotes (Flowtopia, from $45/month) charts cumulative call versus put
  dollar flow, plus 0DTE gamma levels. A review on his Whop page says the strategy "combine[s] trade analytic and
  flow". So options flow probably acts as a directional filter on the ORB. That part can't be tested without
  historical options-flow data.
- **The business:**
  - Oasis Trading Group (OTG): VIP at $35/week; Highroller mentorship at $75/week (about $83/month if paid yearly);
  - he claims 72,000+ Discord members over 7 years, and the Whop page shows 4.6 stars from about 294 reviews;
  - weekly prop-firm giveaways, plus the referral links above.

  The site's own disclaimer: "Results vary and aren't typical." No audited track record is published.

## Quick test: textbook 15-min ORB on NQ (2026-12-16)

`research/influencers/orb_nq_check.py` tests the generic versions of his named setups, not his exact rules. Data:
Yahoo NQ=F 5-min bars for 48 sessions (2026-10-07 to 2026-12-15). Costs: 1.12 points per trade for one MNQ.

| setup | trades | win rate | avg net/trade | 90% range of the average |
|---|---:|---:|---:|---|
| 15-min ORB, 1R target | 42 | 45% | +9.6 pt | −47 … +66 pt |
| 15-min ORB, 2R target | 42 | 43% | +33.4 pt | −38 … +104 pt |
| inverse ORB (fade back into the range) | 30 | 50% | +27.1 pt | −11 … +65 pt |
| baseline: long from 9:45 to the close | 48 | 46% | −95.1 pt | — |

**Read this with care.**
- **NQ fell about 15% over the sample** (about 31,200 to 26,400). All of the ORB profit came from **shorts**:
  - at 1R: shorts +1,206 pt over 19 trades, longs −805 pt over 23 trades;
  - at 2R: shorts +2,479 pt, longs −1,079 pt.

  That's what a falling market looks like, not evidence of an edge.
- **Every range includes zero.** 48 days is far too few.
- **The win rates are nowhere near** the "83%" or "90%" in his titles.

A real test needs years of 1-minute NQ data, which is paid (for example Databento or FirstRate Data), and his
exact rules.

## What StockPilot has already shown about ORB (stocks, not NQ)

- **Round 1** (`research/runs/2026-11-06-round1/REPORT.md`): the app's `orb` strategy took 1,497 signals.
  - Average result per trade: −0.015% before costs and −0.146% after.
  - The move in the 30 minutes after a signal was +0.009%, with a 90% range of −0.021% … +0.039%, which is
    indistinguishable from zero.
- **Phase 2, P2-H2** "gap stocks in play" (`research/runs/2026-11-07-phase2/REPORT.md`): a 5-minute ORB on gapping,
  high-volume stocks, a stricter version of the same idea.
  - Holdout result: −0.184% per trade over 278 trades. Rejected.

These tests don't settle it for NQ futures. Futures costs are far lower (about a quarter-tick spread plus a few
dollars of commission per contract), and the index behaves differently from single stocks. A fair test of *their*
version needs:
1. Their exact rules from the transcripts.
2. NQ or MNQ 1-minute history. Alpaca has no futures data, so this means a new data source.
3. A pre-registered test with real futures costs and prop-firm rules (daily loss limit, trailing drawdown).

## Strategies (exact rules)

None recorded yet: the transcripts are needed.
