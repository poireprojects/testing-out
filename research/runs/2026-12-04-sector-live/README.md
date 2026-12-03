# Sector agents: real-model verification (Dec 3 rehearsal, Dec 4 live day)

The user asked for this check after 1.4.1. All three research agents should produce sourced picks or passes before
the 9:20 cutoff, and the lead should act on fresh quotes. The output is the three briefs, the lead's decision and
the reconciled end-of-day result. A cash day is a valid outcome. Everything is paper only, with fills simulated at
the quote and no orders sent.

## What the user decided (2026-12-03)

- **Provider:** an Anthropic API key, added by the user as the `ANTHROPIC_API_KEY` environment variable in the
  cloud environment "testing-out". Only a new session picks it up. Default model: `claude-sonnet-5-5`, which can be
  changed with the script's argument.
- **Timing:** first a rehearsal on the evening of Dec 3, then the live session on Friday Dec 4.
- **Sources:** the environment's network now allows the 12 companies' IR and news hosts and the three newswires.
  `sec.gov` was already allowed. Some of these sites block scripted requests (businesswire.com returns 403 from
  Akamai), so the rehearsal shows what the agents can really read.
- **Fresh quotes on the live day:** these need Alpaca's data API. The `data.alpaca.markets` network secret needs the
  `APCA-API-KEY-ID` header as well as the secret-key header, and only the user can add it in the environment's
  settings. Until then the API answers 401, and `live_day.py live` stops on purpose instead of trading on stale
  prices.
- **Spending:** charged only by the model calls of the 3 research agents and 1 lead per run. Estimate: 0.5–1.3M input
  tokens per run. The user can cap spending on the key in the Anthropic Console.

## Steps for the session that has the key

```bash
cd /home/user/testing-out
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt     # if .venv is missing
bash research/runs/2026-12-04-sector-live/start_starnet.sh claude-sonnet-5-5
export STARNET_KEY_FILE=/tmp/sn-home/key
# rehearsal (any time): ~4 agent runs
.venv/bin/python research/runs/2026-12-04-sector-live/live_day.py rehearsal research/runs/2026-12-04-sector-live/rehearsal
# live day: start before 8:30 New York time (13:30 UTC) on Friday Dec 4; it runs until 16:05 New York time
.venv/bin/python research/runs/2026-12-04-sector-live/live_day.py live research/runs/2026-12-04-sector-live/live
```

- Run `live` in the background and keep a Monitor on its `run.log`. If the container restarts, run the same command
  again with the same folder: unanswered requests are resent with the same Idempotency-Key, and StarNet replays them
  instead of running them twice.
- Results: `rehearsal.view.json` / `final.view.json` hold what the Overview page shows (briefs, lead, result), and
  `*.rows.json` holds the raw database rows, including each agent's full answer. Don't commit `paper.db` or the
  StarNet data.
- Report to the user:
  - the three briefs: pick or pass, source and its publication time, whether each arrived by 9:20, and the real
    minutes each took;
  - the lead's decision, or the cash day and its reason;
  - the reconciled result: entry and exit at the quoted ask and bid, fees, the portfolio's P/L against the
    same-sector comparison, and model tokens.

## Harness check (free)

`live_day.py rehearsal` was dry-run against the scripted StarNet stand-in (`tests/sector_fake.py`) on Dec 3. It sent
three research requests, recorded the answers and rejected a scripted pick whose highest price was far from the real
market. With no nomination, the desk held cash and wrote the view and row files. No model was called.
