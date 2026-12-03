# StarNet news check (shadow mode)

This checks whether an AI that reads company news can help StockPilot avoid bad intraday buys. When StockPilot
**has already decided** to buy in **paper** mode, it sends the ticker, decision time and setup to one StarNet
research agent. The agent reads the company's recent news and filings and answers **KEEP**, **SKIP** or
**UNKNOWN**, with a short reason, a source link and the source's publication time.

It runs in **shadow mode**:

* It never delays the scanner.
* It never changes, delays or cancels an order. StockPilot keeps sole control of Alpaca; StarNet only gets
  research tasks.
* StockPilot just records what a news filter *would* have done and compares that with what the original paper
  trade actually did.

It is **off by default**, runs **only in paper mode** (never in demo or live), and changes no trading strategy or
live-trading behaviour.

## How StockPilot talks to StarNet (verified, not guessed)

StarNet's connector docs (<https://starnetos.com/docs/connectors>) describe a local, OpenAI-compatible API. It is
also in StarNet's source, which was checked at the released tags **v0.15.4** and **v0.15.5**; the files involved
are identical in both:

* `sidecar/openai-compat.js`
* `sidecar/request-reservations.js`
* `sidecar/result-contract.js`
* `bin/starnet.js` (port discovery)

| What | Where it is verified |
|---|---|
| `GET /health` → `{"status":"ok","platform":"starnet-agent"}`, no key needed | openai-compat.js |
| `POST /v1/chat/completions` (`stream: false`) starts a real agent run, with web search and page reading, and returns its final answer | openai-compat.js; a real run in this container (below) |
| Loopback only (127.0.0.1); bearer key = the `STARNET_API_KEY` environment variable (at least 16 characters). Without it the API is off (`403 api_disabled`); with a wrong key it answers `401` | openai-compat.js, apiauth.js |
| `Idempotency-Key` header: the same key and body replays the saved answer, even after a StarNet restart, with no second agent run. An interrupted run answers `409` and is never re-run | request-reservations.js |
| `response_format: json_schema` is validated by StarNet and gets one repair pass | result-contract.js |
| The desktop app picks a new port each launch. Its workspace owner file and the listening port of that process give the address (the `starnet` CLI finds it the same way). `npm start` uses 8787 | bin/starnet.js |
| The answer reports token usage, not dollars | openai-compat.js |

A shared-folder request/response workflow was **not** used: the local API does the whole job, and StarNet has
nothing that watches a folder for these tasks.

StockPilot's client is in `stockpilot/starnet/client.py`. The news check itself (task, validation, storage,
retries and report) is in `stockpilot/starnet/newscheck.py`.

## What the agent is asked

* The task includes the ticker, the decision time (New York time and UTC) and the setup: strategy, price, stop,
  target, the scanner's reasons and the day's move.
* Use only information **published at or before the decision time**. Prefer the company's investor-relations
  releases and SEC filings. Look back at most N days (setting "news counts if newer than", default 7).
* **SKIP** only for specific negative information with a source: for example, a guidance cut published alongside
  an earnings beat.
* **UNKNOWN** if the evidence is missing, stale, ambiguous or unverifiable.

StockPilot does not take the agent's word for the rules. It records a KEEP or SKIP as **UNKNOWN** (keeping the
raw verdict and the reason it was downgraded) if any of these hold:

* the source link is missing or not http(s);
* the publication time is missing;
* the source was published after the decision;
* the source only has a date (no time) on the decision day itself, so it can't be shown to come first;
* the source is older than the age limit;
* a SKIP has no reason.

## No repeat charges

* **One agent, one request per distinct candidate.** A second buy of the same ticker on the same day shares the
  first answer.
* There is a daily cap ("requests per day", default 10). A request that never reached StarNet (StarNet offline)
  doesn't count against the cap.
* StockPilot stores the exact request body and Idempotency-Key **before** sending, and every retry resends exactly
  those bytes. A timeout, a lost connection or a StockPilot restart therefore makes StarNet replay its saved
  answer instead of running (and billing) the agent again.
* If StarNet says a run was interrupted (`409`), StockPilot records UNKNOWN and **does not** re-send.
* "check connection (free)" calls only `/health`, `/v1/capabilities` and `/v1/models`, which never run a model.
  "send test request" is one real agent run and asks you to confirm first, because your StarNet model provider
  may charge for it.

## Keeping the comparison honest

* The original decision (quantity, limit, stop, target, score, decision mode and reasoning) is saved **before**
  the request is sent.
* Every candidate is followed through StockPilot's normal exit, including winners StarNet wanted to skip.
* **In time** means the answer arrived before the paper entry filled. **Late** means it arrived after. Late SKIPs
  are reported separately ("late SKIPs, had they arrived in time") and never counted as losses avoided.
* AI Activity → **starnet news check** shows each candidate's verdict, reason, source link, publication time,
  answer time and in-time or late status, plus:
  * how many candidates got a usable answer in time;
  * losses avoided and winning profits missed (in-time SKIPs only);
  * research cost when known, with unknown costs counted and shown;
  * the net difference against taking every original paper trade.
* StarNet reports tokens, not dollars, so research cost stays **"unknown"** unless you enter your model's prices
  (settings → research cost → per token), or pick "free" for a local model. Even then it is a lower bound: StarNet
  makes small follow-up calls after a run (memory notes) that are not in the reported tokens.
* **If most answers arrive late, the screen says so plainly.** That means the research would have to start on the
  watchlist earlier to matter.

### Expect most answers to be late

StockPilot's entries are limit orders that usually fill within seconds. A StarNet agent run that searches the web
and reads pages takes tens of seconds to several minutes. So with research starting at the buy decision, **most
answers will probably arrive after the entry**. That is a real finding, not a bug. If the screen shows it, the
next step is to send watchlist names to StarNet before the open, rather than at the moment of the buy.

## What was verified

### Simulated (fake StarNet, no agent, no model)

`tests/test_starnet_newscheck.py` (25 tests) runs against `tests/starnet_fake.py`. That fake reproduces StarNet's
HTTP behaviour from its source (auth, `api_disabled`, Idempotency replay, `409` interrupted) and scripts every
answer. The tests cover:

* KEEP; SKIP with a source; UNKNOWN; the six downgrade rules; the narrow prompt;
* a late answer, reported separately, with the "most answers arrived late" headline;
* losses avoided, wins missed, and known versus unknown cost;
* one request per ticker per day and the daily cap;
* a timeout retry that replays a byte-identical body (one agent run), a restart that resumes with the same key,
  and an interrupted run that is not re-sent;
* StarNet offline: UNKNOWN, never reached, the cap not used;
* api disabled, wrong key, non-loopback address refused, and desktop port discovery;
* the engine hook:
  * a paper buy is handed to StarNet and the order is unchanged (a SKIP doesn't stop or close the trade);
  * nothing is sent with the feature off;
  * demo and live engines have no news check at all.

The full existing suite also passes (`python -m pytest -q`: 844 passed, 8 skipped; the 8 need Alpaca paper keys).

### Real round trip (real StarNet, free local model, in the build container)

This was a **real** StarNet run, but **not your setup**: it is StarNet v0.15.5 (its latest release) run from its
own source in the cloud build container, on a **free local model** (Llama 3.2 3B Instruct, 4 CPU cores, through a
small OpenAI-compatible server). No paid provider was used. StarNet was started with `STARNET_API_KEY` set and
with its `/v1` runs pointed at that model (`STARNET_V1_PROVIDER=custom`, `STARNET_V1_MODEL=llama3.2-3b-local`,
`CUSTOM_OPENAI_BASE_URL`). StockPilot found it at address `auto` and sent the request through
`AppController.sendStarNetTest`, the code behind settings → "send test request".

**First attempt (error, handled correctly).**
* StarNet started a real agent run and sent the model a 14,499-token prompt with 44 tools.
* The model server sent no response headers for 5 minutes, so StarNet ended the run with `502`. That was a
  limitation of the scratch model server, which waited until the whole answer was ready before replying.
* StockPilot recorded the request as failed, with verdict UNKNOWN. Its two retries used the same Idempotency-Key,
  so StarNet replayed its saved error and the model received exactly **one** request: no repeat run.

![first attempt: StarNet's error shown in StockPilot](starnet/real-roundtrip-first-attempt-502.png)

**Second attempt (answered).** The model server was changed to reply at once and keep the stream alive.
* NVDA test request, decided 2026-12-03 13:30:55 New York time; answered in **441 s** (StarNet run status
  `completed`, version `v0.15.5`, 14,499 prompt and 48 answer tokens).
* The 3B model answered without searching: `{"verdict": "SKIP", "reason": "No negative information found …",
  "source_url": "null", "source_published_at": "null"}`.
* StockPilot's own check recorded it as **UNKNOWN** with the note *"SKIP downgraded to UNKNOWN: no source link,
  no publication time"*, which is exactly the case the rule is for.
* This also found a bug, now fixed: the model's string `"null"` was shown as a clickable source link.
  Placeholder strings now count as missing, and only http(s) addresses are shown as links. The regression test
  uses this exact answer.

![real round trip: StarNet's answer shown in StockPilot](starnet/real-roundtrip-nvda.png)

What the real run shows:
* **The plumbing works end to end:**
  * discovery;
  * the key;
  * a real StarNet agent run started over `/v1`;
  * the answer validated, stored and shown in AI Activity;
  * no repeat runs on retries.
* **A 3B model is far too weak for this job.** It skipped the web search and gave an unsourced, self-contradicting
  verdict. Use a capable model in StarNet (whatever you normally use with it) and expect a few minutes per
  answer.
* **Speed decides whether it can matter.** 441 s is far longer than a paper entry takes to fill, so a request
  started at the buy decision will almost always be late.
* **Cost is higher than the reported tokens.** After a run, StarNet made two small extra model calls of its own
  (memory and "learning" notes, 341–503 prompt tokens each). These are not included in the token usage `/v1`
  reports back. On a paid provider the real cost per request is therefore somewhat higher than "per token" shows.

What could **not** be done here: a run with your StarNet desktop install on Windows and your signed-in
provider. That is the "Try it on your Windows laptop" section below.

Simulated screenshots for comparison (scripted answers from `tests/starnet_fake.py`, **not** StarNet), plus the
settings card:

![simulated results panel](starnet/panel-SIMULATED.png)

![settings card](starnet/settings-card.png)

## Try it on your Windows laptop

You need StarNet (the desktop app) with a model provider signed in, and StockPilot 1.3.0 or newer.

1. **Install StockPilot 1.3.0.** On GitHub → Releases, download `StockPilot-windows-setup.exe` from the newest
   "StockPilot 1.3.0" release and run it. It upgrades in place and keeps your settings and keys.
2. **Make sure StarNet works on its own.** Open StarNet, check a model provider is signed in, and send one
   message to its agent. That is the model the news check will use.
3. **Create the shared key.** In StockPilot: **settings → StarNet news check (shadow) → create key**.
   StockPilot makes a random key, saves it in the Windows credential store and sets it for StarNet as the
   `STARNET_API_KEY` user environment variable (it runs `setx`).
4. **Restart StarNet so it sees the key.** Right-click StarNet's tray icon → **Quit StarNet** (closing the window is
   not enough), then open StarNet again from the Start menu. If you'd rather set the variable yourself, use **copy**
   next to the key in StockPilot. Then go to Windows Settings → System → About → Advanced system settings →
   Environment Variables → User variables → New: name `STARNET_API_KEY`, value = paste. Restart StarNet.
5. **Check the connection (free).** In the same StockPilot card, leave the address on `auto` and the agent on
   `starnet-agent`, then click **check connection (free)**. It should say it found StarNet and the agent. No model
   runs.
6. **Optional: one real test.** Type a ticker (e.g. `AAPL`) next to **send test request**, click it, read the
   warning and click **send**. This is one real agent run and your provider may charge for it. After a minute or
   a few, the answer appears in the card. It also appears under **AI Activity → starnet news check**, marked
   TEST (tests never count in the comparison).
7. **Turn it on for paper trading.** Switch to **paper (practice)** at the top of settings, then turn on **check
   paper buys with StarNet**. Optionally set **research cost** to "per token" with your model's prices, so the
   cost isn't "unknown".
8. **Watch the results.** Open **AI Activity** and click **starnet news check** at the top of the decisions panel.
   Each paper buy appears with its verdict, reason, source, timing (in time or late) and, once the trade closes,
   its profit or loss. The summary at the top answers "did it help?".

To stop: turn the switch off. Requests already sent finish in the background; nothing else is sent.

## Settings (settings → StarNet news check)

| Setting | Default | Meaning |
|---|---|---|
| check paper buys with StarNet | off | Paper mode only. Never changes an order. |
| StarNet API key | none | Saved in the OS credential store. Must equal StarNet's `STARNET_API_KEY`. |
| StarNet address | `auto` | Finds the desktop app (new port each launch), then 127.0.0.1:8787. Only 127.0.0.1/localhost is accepted. |
| agent | `starnet-agent` | StarNet's generic agent, or the name of one agent on your StarNet crew. |
| requests per day | 10 | Hard cap on StarNet runs per trading day. |
| news counts if newer than | 7 days | Older sources are recorded as UNKNOWN. |
| research cost | unknown | `unknown`, `per token` (your $/million tokens in and out) or `free`. |
