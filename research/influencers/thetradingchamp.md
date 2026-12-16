# TheTradingChamp (@thetradingchamp): public trading content

Scope: only what they publish about trading and their trading business. Nothing personal.

## Sources read

| Date read | Source | How |
|---|---|---|
| 2026-12-16 | Link-in-bio page `link.me/thetradingchamp` | Jina reader |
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
