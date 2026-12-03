# Premarket sector agents (paper only)

Three StarNet research agents each cover one industry permanently. They research before the market opens and
compete for at most two places in a small **paper** portfolio. A fourth StarNet agent, the lead, picks at the open
and StockPilot trades its picks. Everything is sold before the session ends, and the result stays on the Overview
page.

| Desk | Companies | Sector ETF shown for context |
|---|---|---|
| Semiconductors | NVIDIA (NVDA), AMD, Broadcom (AVGO), Micron (MU) | SMH |
| Banks | JPMorgan (JPM), Bank of America (BAC), Wells Fargo (WFC), Citigroup (C) | KBE |
| Airlines | Delta (DAL), United (UAL), American (AAL), Southwest (LUV) | JETS |

It never trades real money. The app creates the sector desk only in paper mode; in demo and live mode it doesn't
exist. Its portfolio is tracked separately from the scanner's trades.

## What you need

- StockPilot 1.4.1 or newer, in **paper** mode, with your Alpaca paper keys saved (the same setup the scanner
  uses; the desk reads its quotes from that connection).
- StarNet 0.15.4 or newer running on the same computer, with its API turned on. If the 1.3.0 news check already
  connects, nothing more is needed. Otherwise follow [STARNET.md](STARNET.md) (create the key in Settings, restart
  StarNet, "check connection").
- **Both apps running and the computer awake and online from 8:30 a.m. New York time (6:30 a.m. in Colorado) until
  the close** (4:00 p.m. New York, 2:00 p.m. Colorado; 1:00 p.m. New York on early-close days). While the sector agents
  are on, StockPilot asks Windows not to idle-sleep the night before a trading day and during the session. It
  can't stop a closed lid or the power button from putting the laptop to sleep, and it can't wake a sleeping
  computer. Plug the laptop in, and set "When I close the lid" to "Do nothing" if the lid will be closed.

## Turning it on

1. Overview → the "premarket sector agents" card → **turn on sector agents**. Or Settings → "premarket sector
   agents" → **run the sector agents**. Turning it on also runs the free StarNet connection check.
2. Optional, in the same settings card:
   - **sector portfolio starts with**: its own paper money (default $100).
   - **names per day**: 1 or 2.
   - **second paper account**: see "Fills" below.
   - **StarNet agents**: run a desk on one of your own roster agents.
3. Optional: Settings → StarNet → **research cost** → per token, with your model's prices. Model cost is then
   counted in dollars; otherwise the app shows tokens and marks the cost "unknown".

You don't write any prompts. Each desk's instructions are built in: its four companies, where each company
publishes, what moves one company and what moves the whole group, and peers to check. StarNet creates the four
agents itself the first time each one is used: `api-stockpilot-semis`, `api-stockpilot-banks`,
`api-stockpilot-airlines` and `api-stockpilot-lead`. StockPilot sends an `X-StarNet-Session-Id` header, so each
desk is a separate, persistent StarNet agent with its own memory. The three desks run at the same time. If you
type the name of an agent from your StarNet roster for a desk, that desk runs on that agent's model.

StarNet's log will say `identity fallback: agent api-stockpilot-semis not in roster ... run proceeds on the
station persona/default model`. That is expected. The desk still gets its own agent, transcript and memory
(StarNet keys them by the session id), but it runs on your station's default model unless you name a roster agent
for it.

## A trading day

Times are New York time. Colorado time is two hours earlier. The exchange calendar decides which days are trading
days, so holidays and early closes are handled.

| Time | What happens | What you see on Overview |
|---|---|---|
| 8:30 | Three research requests go out at once, one per desk. Each includes premarket prices with their timestamps, the companies, peers and the desk's **own earlier calls and how they turned out** | Three cards marked "RESEARCHING · n min"; a notification |
| by 9:20 | Each desk returns a brief: one pick or a pass, what changed, whether it affects one company or the whole group, the primary source and its publication time, how much the stock already moved, why an opportunity may remain, the highest price it would pay, and a stop | "PICK NVDA" or "PASS" with the reasoning and a link to the source |
| 9:20 | Deadline. A brief that arrives later is kept and labelled **LATE**; the lead never sees it. No brief at all is labelled **MISSING** | LATE / MISSING in amber |
| 9:30 | The lead sees the timely, verified picks and the live bid/ask (or is told that a quote isn't usable). It chooses up to two names and a dollar size for each, or holds cash, and says why it passed on the others. If nothing was nominated, the desk holds cash without calling the lead, so there is no charge | The lead card: buys, passes and reasons |
| after the answer | A **new** quote is fetched. A buy fills against it only if the ask is at or below the agent's highest price and the spread is within your limit. If not, the app keeps checking for up to 30 minutes after the open (20-minute lead window plus 10). The app never claims a price from before the answer | Bought price and time, or "not filled" with the reason |
| during the day | Stops and targets are watched on live quotes | Holding / sold, with $ result |
| 3:50 (12:50 on early-close days) | Everything is sold (your "flatten before close" setting) | Exit prices |
| 4:00 | The day's result is written and stays on screen until the next session | "today's result" and the record |

StockPilot checks every brief itself. A pick shows on its card as **NOT VERIFIED**, and is not sent to the lead,
if any of these hold:

- the ticker is not one of the desk's companies;
- there is no primary source link;
- the publication time is missing, has no time zone, or is later than the brief;
- the source is older than 96 hours;
- the highest price is missing or more than 25% away from the market.

## Your limits apply

The lead picks and sizes, and StockPilot clamps every buy to your safety rules:

- **max per trade**, scaled to the sector portfolio's size;
- **risk per trade** if the stop is hit;
- the **stop range**;
- **max spread**;
- **price range**;
- **minimum order**;
- **positions at once** (at most two names);
- the **daily loss limit**;
- the portfolio's own cash.

When a buy is cut down, the card says so ("sized down from $50.00 to $20.00 by your limits").

## Fills

- **Default: simulated at the quote.** No order is sent anywhere. A buy fills at the live **ask** and a sale at
  the live **bid**, so the full spread is paid. SEC and FINRA fees are added. The app shows "FILLS SIMULATED AT
  QUOTE" on the card.
- **Real Alpaca paper orders.** In Alpaca, open a **second** paper account (Paper Trading → account menu → open
  a new paper account). Paste its keys into Settings → premarket sector agents → second paper account → "test +
  save". StockPilot refuses the scanner's own account, so the two never share cash, positions or orders.
  - Buys are marketable DAY limit orders, never above the agent's highest price. Sales are market orders.
  - Each order carries a deterministic client order id (`sp-sector-YYYYMMDD-TICKER-in` / `-out`), so a restart
    finds the order it already sent instead of sending another.
  - The card shows "ALPACA PAPER FILLS" and the account's last four characters.
- **Each position keeps the account that opened it.** The fill method is chosen once a day, at the open. A
  position is then only ever traded there, including after a restart. If that account isn't available (its keys
  were removed or replaced, or it doesn't answer), the position shows "waiting" and is not touched until the
  account is back. It is never moved to simulated fills or to another account.
- **Partial sales.** If a sale fills only partly, the position stays open with what's left. The rest is sold
  under a new order id (`-out2`, `-out3`, …). Cash, fees and the result count every part.
- **Fresh quotes only.** A buy, a simulated sale, a stop or a target uses a quote no older than your "max data
  age" setting (90 s by default). A close-out on a real paper account is a market order and doesn't wait for a
  quote. The comparison prices also have to be fresh. A stock without them is left out of that day's scores,
  and the result says which.

## Judging it

- **Every timely, verified nomination is scored, including the ones the lead passed on.** Each is measured from
  the ask when the decision came back to the bid at the close-out ("pick from the decision to the close-out").
  It is compared with an equal-weight basket of that desk's four stocks over the same minutes.
- **The day's result** shows:
  - the sector portfolio after spread and fees;
  - model cost (tokens, and dollars when you set prices);
  - the portfolio net of model cost;
  - a **same-sector comparison fixed at decision time**: the same dollars spread evenly over the four stocks of
    each bought name's sector, bought and sold at the same moments, after spread and fees. On a cash day it uses
    all twelve stocks;
  - the **existing scanner**: realized result after fees, minus its AI cost, for the same session.
- **The record** shows, for each desk:
  - days, picks, passes, missed deadlines and late briefs;
  - how often its picks beat its own sector, and their average move;
  - what its bought picks made.

  The last 15 days are listed with each desk's call, what was bought, and the agents' dollars beside the
  comparison and the scanner.

## Restarts and charges

- Every StarNet request is saved with its Idempotency-Key and exact body **before** it is sent. After a restart,
  unanswered requests are sent again with the same key and body. StarNet then replays the saved answer, or waits
  for the run still in progress, instead of starting a new run. Nothing is run or paid for twice.
- There is one research request per desk per day and one lead request per day, enforced by the database.
- The lead's deadline (the open plus the lead window, 20 minutes by default) is judged by when its answer actually
  reached StockPilot. An answer that arrives later is kept for the record and never traded, even if the app hadn't
  checked the clock yet. This also applies to an answer StarNet replays after a restart.
- Each buy is written to the database before any order. After a restart, a decision that was already executed
  isn't executed again. A real paper order is looked up by its client order id.
- If StockPilot starts after 9:20, there is no research that day: all three briefs show as MISSING and the
  portfolio holds cash. If it starts after 8:30 but before 9:20, research starts late and the card says so. If it
  isn't running during the lead window, there is no trade and the card says so. If it was off at the close-out,
  positions are sold at the next chance and labelled "closed late".

Daily cost: at most four StarNet agent runs, three briefs and the lead, plus zero lead runs on days with no
nomination. Research agents browse the web, so a brief can take several model calls. Your StarNet model provider
bills them; the cards show the tokens for each one.

## How it was verified

The parts below were checked as follows.

| Part | How |
|---|---|
| Partial sales, each position keeping its fill method and account across restarts, fresh quotes for fills and comparisons, the lead deadline judged by arrival time, upgrading a 1.4.0 database | `tests/test_sector_correctness.py` (1.4.1): same setup as below, plus a stand-in for a second Alpaca paper account. Each test fails on 1.4.0 |
| Schedule, deadline, LATE/MISSING, lead decision, sizing, fills at the quote, stops/targets, close-out, early close (13:00), holidays/weekends, result, record, next-day prompt with the agent's own history, restarts without duplicate model runs or trades, StarNet offline, late lead, unverified pick, demo/live exclusion | `tests/test_sector_desk.py`: the real engine, calendar, desk and StarNet client on a manual clock, with **demo prices** and a **scripted StarNet stand-in** (`tests/sector_fake.py`, which runs no agent). The test asserts that the three research requests are in flight at the same time, on three different session agents |
| StarNet interface | A **real StarNet v0.15.5** sidecar, with a free local model (Llama 3.2 3B on CPU) as its provider, accepted the three research requests sent together. It created the three session agents `api-stockpilot-semis`, `api-stockpilot-banks` and `api-stockpilot-airlines` and ran them, with StockPilot's real client, request bodies and Idempotency-Keys. Each agent began its own industry research. The first model steps were web searches for "JPMorgan Chase overnight news", "Delta Air Lines earnings", "semiconductor news December 3 2026" and "Bank of America overnight news". The clock and prices in that run were simulated. That small CPU model needed about 9 minutes per step, so no brief finished within 45 minutes and the run was stopped. A full real research-to-close day was not run here. Real research quality depends on the model your StarNet uses |
| Real paper fills | `AlpacaPaperFills` placed a real fractional DAY limit buy and a market sale of NVDA on an Alpaca **paper** account on 2026-12-03 (0.033397 sh, $149.678 → $149.692). Resending the same client order id returned the existing order instead of creating a second one |
| Real quotes | The desk reads quotes through StockPilot's existing Alpaca data connection, the same code the scanner uses. That connection could not be authenticated from the development environment, so the desk's quote handling was tested on demo prices |

## Screenshots

These come from the test setup: demo prices, the scripted StarNet stand-in and fills simulated at the quote. They
are not real research.

Before the deadline, while the three desks research:

![research](sectors/overview-research.png)

After the open, holding the lead's picks:

![trading](sectors/overview-trading.png)

After the close, with the day's result and record:

![closed](sectors/overview-closed.png)
