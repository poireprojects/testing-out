# Code quality and maintainability review · 2026-12-03 (after 1.4.0)

Scope: the whole repository at the 1.4.0 commit, 477 tracked files:

| Area | Python lines |
|---|---|
| `stockpilot/` (the app) | 18.8k, plus 5.2k lines of QML |
| `autotrader/` | 11.2k |
| `scripts/` | 5.4k |
| `tests/` | 610 test functions, 852 collected |

Method:

- An import graph from each entry point: the app (`stockpilot.__main__`), the research CLIs, scripts and tests.
- A whole-repository cross-reference of every function and class, counting uses in Python, QML, the PyInstaller
  spec, the CI workflow and the installer script.
- QML-facing slots and properties compared against the QML files.
- `vulture` and `pyflakes`, run from a scratch folder; nothing was added to the project.
- A normalised-AST search for structurally identical functions.
- Each finding was checked by reading the code. Tools that don't see QML or Qt callbacks report false positives;
  those are excluded and listed at the end.

Nothing has been deleted yet. The plan at the bottom orders the work from no-risk to needs-your-decision.

---

## A. Closed research shipped and tested as if it were live (the big one)

### A1. `autotrader/`: 11.2k lines, plus about 4.4k lines of tests in 11 files
**Why it's unnecessary.** Phase 5 was closed as inconclusive on 2026-11-11, with zero model decisions
(`research/runs/2026-11-07-phase5/CLOSED.md`). The investing pilot is marked "Not approved; the forward clock has
not started" (`research/README.md`). The app never imports the package (confirmed by the import graph), and it
is not bundled.

The test files are:

- `test_autotrader*.py`
- `test_invest_*.py`
- `test_phase5_*.py`

**Impact of removing it.**

- About 15.6k fewer lines, a third of the Python in the repository.
- About 250 fewer tests, so a much faster CI test job.
- `requirements-research.txt` loses `anthropic==2.7.0` and `httpx2` (the pinned paid-path SDK).

**Risks.**

- The research write-ups cite these modules and commands. Archived history must stay reproducible.
- `packaging/app_changed.py` and `tests/test_release_gate.py` refer to `autotrader/*` paths to classify pushes
  as research-only. Update those globs; don't just delete them.
- If you ever want to approve the investing pilot, the code has to come back.

**Plan.**

1. Tag the current commit `archive/research-2026-12`.
2. In one commit, delete `autotrader/` and its tests.
3. Change the `research/README.md` links to point at the tag.
4. Keep `research/` (the write-ups, manifests and results). It is documentation, not code.

### A2. Research-only modules inside the app package: `stockpilot/research/*`, `stockpilot/backtest/ai_replay.py`, about 1.9k lines
The app never imports these modules; only scripts and tests do:

- `academic`
- `data`
- `dataset`
- `diagnose`
- `economics`
- `evaluate`
- `events`
- `ledger`
- `phase2`
- `portfolio`
- `ai_replay`

`diagnose`, `economics` and `phase2` aren't tested at all.

**Why it matters beyond line count.** `packaging/stockpilot.spec` uses `collect_submodules("stockpilot")`, so
every one of these modules is frozen into the Windows installer. The installer ships dead research code, and
anything those modules import at load time.

**Impact.** About 1.9k lines out of the app package, a slightly smaller installer, and a clear boundary between
"app" and "research".

**Risks.**

- `stockpilot.research.events` is also used by `autotrader`. It goes away together with A1.
- `research/forward.py` and `research/daily_shadow.py` **are** used by the engine. Keep them unless you take C1.

**Plan.**

1. Delete the modules in the same archive commit as A1.
2. Add an `excludes` safeguard to the spec, or narrow it with `collect_submodules("stockpilot",
   filter=...)`.

### A3. One-off research scripts: 24 of the 29 files in `scripts/`, about 4.5k lines
Nothing in CI, the app or the docs calls most of them:

- `download_history`, `download_phase2`, `download_phase3`
- `phase4_audit`, `phase4_collect`, `phase4_test`, `phase4_corrected`
- `phase5_audit_answers`
- `research_phase2`, `research_phase3`, `research_phase3_ml`, `research_phase3_review`
- `research_report`, `research_report_phase2`, `research_report_phase3`, `research_round1`
- `report_charts`, `reset_capital_risk`
- `train_shadow_model`, `llm_consistency_audit`, `real_history_report`, `ai_modes_from_recorded`
- `freeze_baseline`, `reproduce_baseline`

Four pairs of them contain copy-pasted helpers: `style()` twice, `alpaca()`/`clients()`, `feats()`, and
`report()`.

**Keep:**

- `screenshots.py` (CI uses it);
- `live_paper_shots.py` and `ollama_shim.py` (referenced in OPERATIONAL-STATUS);
- `make_icons.py` (rebuilds the icon);
- `forward_report.py` (the README tells users to run it).

**Risk.** `reproduce_baseline.py` is the documented way to re-verify the frozen build-20 result. Keep it in the
archive tag and point to it, or keep that single file.

**Plan.** Remove them in the archive commit. Update `research/README.md` and `test_phase4_corrections.py` (it
imports `phase4_corrected`, so it goes too).

---

## B. Redundant work at run time

### B1. The UI thread rebuilds everything every 5 seconds (`stockpilot/ui/controller.py:282`, `_refresh_history`)
Every 5 s, on the GUI thread, and whether or not anything changed, it:

- re-reads 150 AI decisions and 150 orders and re-parses JSON for each;
- rebuilds the news-check summary;
- runs `sector_view` (around 15 queries);
- recomputes the whole `performance_report`;
- resets three list models;
- emits five change signals.

QML then redraws every list.

`_refresh_sectors` also calls `credentials.load_alpaca_keys("sector_paper")` each time. On Windows that is a
Credential Manager lookup every 5 seconds. (This one is mine, from 1.4.0.)

**Impact.**

- Less GUI-thread SQLite work.
- No lost scroll or selection position in lists.
- No keyring traffic.
- Most visible on slower laptops and when the database grows.

**Risk.** Low. Keep the same data; only skip the work when nothing changed.

**Plan.**

1. Read `MAX(id)` / `MAX(updated_at)` per table and refresh a list only when it moved.
2. Cache `separateAccount` and update it only from `saveSectorPaperKeys` / `deleteSectorPaperKeys`.
3. Move the queries off the GUI thread. A worker plus a queued signal is the pattern `checkStarNet` already uses.

### B2. Snapshot fields nobody reads
`_build_snapshot` (`trading_engine.py:1980-1985`) adds `"starnet"` and `"sectors"` entries on every 2-second tick,
including `pending()` and `busy()` calls that take the worker lock. No QML and no Python reads them; the
controller asks the desk directly.

**Plan.** Delete both entries. **Risk:** none found. Grep the tests first.

### B3. The `glossary` property duplicates `explain()` (`controller.py:371`)
QML uses only `app.explain(term)`. The constant `glossary` map is never read.

**Plan.** Delete the property. **Risk:** none.

---

## C. Features that can't do anything any more (product decisions; I recommend removing them)

### C1. Quant "strategy filter" gate and shadow model
The shipped model card (`stockpilot/assets/models/strategy-filter-v1.json`) is `stage: "shadow",
paper_eligible: false`, so `QuantGate.may_gate()` can never return true. The gate path in
`trading_engine.py:1251+` and `QuantSettings.gate_paper_entries` are therefore dead. Only the shadow prediction
logging runs, for a model whose card says "no candidate demonstrates an adequate expected advantage after costs".
`ModelRegistry.set_stage` and `cards` are used only by tests.

**Impact.**

- About 400 lines across `stockpilot/quant/*` and the engine.
- One settings group and the model asset removed.
- Less work on every scan.

**Risk.**

- The Performance page shows the model card. Remove that panel at the same time.
- Users' saved settings still hold a `quant` block. That is fine: `AppSettings` uses pydantic's default
  `extra="ignore"`, so the old block is silently dropped on load. `test_profiles` and the settings tests should
  confirm this.

### C2. Forward research recorder and daily shadow (`research/forward.py`, `research/daily_shadow.py`)
These record every candidate and score it later for research programs that are now closed, and they keep growing
the database. They are visible on the Performance page as "forward evidence".

**Decision for you:** if you no longer read that panel, remove both, together with
`QuantSettings.forward_ledger`. That is about 600 lines plus tables. Keep the tables in existing databases;
just stop writing to them.

### C3. Legacy pattern-day-trader guard (`config.py:55`, `risk/engine.py:227`, Settings row)
The rule was retired on 2026-06-04, the guard is off by default, and Alpaca no longer enforces it.

**Risk.** The README says to check with Alpaca before relying on the retirement. Removing it is safe if you're
satisfied with that.

### C4. Old-brand migration (`stockpilot/legacy.py`, 212 lines; `tests/test_legacy.py`, 171 lines)
It moves data, keys and the autostart entry from the app's pre-1.1.0 name. Every install since 1.1.0
(2026-11) has already run it at first start.

**Keep `legacy.order_prefix`**: `order_manager.py:86` uses it to recognise old open orders. Delete the rest once
you've started 1.1.0 or later at least once on every machine you use. **Risk:** an old install that skips
straight to a newer build would keep its data under the old folder name.

---

## D. Duplicate logic to consolidate

| Duplicate | Where | Plan |
|---|---|---|
| StarNet background worker: queue, resume, pump, shutdown, `wait_idle`, `_submit`, retry loop | `starnet/newscheck.py:255-400` and `sectors/desk.py:170-230, 842-940`. `_submit` and `wait_idle` are structurally identical | Extract a `StarNetJobRunner` (persisted request row → idempotent send → retry/backoff → handler). Both features keep their own tables and handlers. About 150 lines saved, and one place to fix retry and replay bugs. **Risk:** both have restart tests; run them before and after |
| ISO-time parsing | `broker/sim_broker.py:312 _dt` and `storage/db.py:244 from_iso` are identical | `sim_broker` imports `from_iso` |
| Cent rounding for fees (`_ceil_cent`) | `risk/fees.py`, `research/portfolio.py`, `autotrader/simulate.py`, `scripts/phase4_test.py` | After A1/A3 only the `risk/fees.py` copy remains |
| LLM provider wrappers (`complete_json`, `health`) | `stockpilot/ai/providers.py`, `autotrader/providers.py`, two scripts | Disappears with A1/A3 |
| Data-provider wrappers (`get_intraday_bars`) | 3 scripts reimplement it next to `stockpilot/data/*` | Disappears with A3 |

---

## E. Dead code in the app (safe to delete now)

Each item below was verified by search: there are no callers in Python, QML, the spec or CI. "Tests only" means
the only caller is a test of that same function.

| Item | Location | Notes |
|---|---|---|
| `get_fee_activities` | `broker/alpaca_broker.py:203` | not in the `Broker` base class |
| `get_recent_orders` | `broker/base.py:39`, `alpaca_broker.py:130`, `sim_broker.py:144` | abstract method with two implementations, never called |
| `has_broker_data` | `clock.py:184` | |
| `_today` | `data/demo_data.py:248` | |
| `finite` | `decision.py:236` | |
| `open_symbols` | `engine/shadow.py:61` | |
| `is_final` | `models.py:126` | |
| `is_enabled` | `platform_utils/autostart.py:22` | |
| `annualize`, `assert_not_called_unseen` | `research/academic.py:82`, `research/ledger.py:91` | go with A2 anyway |
| `scale_factor` | `risk/sizing.py:59` | |
| `now_ms` | `starnet/client.py:330` | |
| `_short_risks` | `ai/schema.py:31` | |
| `windowGeometry` slot | `ui/controller.py:910` | the window position is restored in Python |
| `deleteAnthropicKey`, `deleteStarNetKey` slots | `ui/controller.py:606, 669` | **No button in the UI.** Either add "remove key" buttons (the Alpaca and sector keys have them) or delete both slots. I'd add the buttons: being able to remove a saved key is a reasonable expectation |
| `last_health_check`, `requests_made`, `total_acquired`, `feed_name`, `ai_health` | `ai/engine.py`, `data/*`, `data/ratelimit.py`, `trading_engine.py:253` | written, never read |
| Unused QML properties | `Card.bodySpacing`, `StatTile.extra`, `Theme.limeDeep`, `PerformancePage.ap` | |
| Unused chart properties | `LineChart.bubbleColor`, `gridColor`, `showAxis`; `BarChart.posColor`, `negColor` (`ui/charts.py`) | each has a getter, setter and signal, but no QML sets them; about 40 lines |
| Unused imports | about 45 in non-test code (pyflakes) | e.g. `trading_engine.py:28-29`, `backtest/runner.py:13,23`, `sectors/report.py:11`, `sectors/desk.py:39`, `sim_broker.py:10` |
| `screenshots/` folder (9 PNGs) | repository root | last updated 2026-11-09, referenced nowhere. CI makes fresh ones as a build artifact |

**Impact.** About 300 lines, no behaviour change. **Risk:** very low. A few of these "unused" imports are
deliberate: `from .charts import LineChart` in `ui/app.py` registers QML types as a side effect, and
`strategies/__init__.py` and `storage/__init__.py` re-export names. Mark those `# noqa: F401` rather than
deleting them.

---

## F. Overly complex code

| Function | Size | Plan |
|---|---|---|
| `sectors/report.py:43 sector_view` (mine, 1.4.0) | 191 lines, 122 branches | Split it into `_next_block`, `_desk_card`, `_lead_card`, `_result_block` and `_history`. Each is already a separate section. Tests already cover the output |
| `trading_engine.py` | 2,026 lines in one class | Pull out the pieces that are already separable: snapshot building (`_build_snapshot`, `_alerts`, `status_line`), the forward and daily-shadow hooks (or delete them, C2), and the quant hook (C1). The sector desk and news check already show the pattern: an object with a `tick()`, called from `_step` |
| `risk/engine.py:123 check_entry` | 156 lines, 62 branches | Keep the order; turn each rule into a small function returning `Optional[str]` and loop over them. Risk-rule tests cover it well. **Do this one carefully**: it is the safety logic |
| `performance.py:61 performance_report` | 116 lines, 50 branches | Recomputed every 5 s (B1); split it while you're there |
| `ui/app.py:102 main` | 232 lines | Startup steps (self-test, legacy migration, single-instance, keep-awake, QML load) as named functions |

---

## G. Not problems (tool false positives, kept so nobody "cleans" them)

- Qt overrides: `hoverMoveEvent`, `hoverLeaveEvent`, `nativeEventFilter`, `roleNames`, `rowCount`, `do_GET`,
  `do_POST`, `handle_*`. Qt or the standard library calls these.
- Controller slots that vulture lists as unused (`saveAlpacaKeys`, `closePosition`, `setSectorAgents`, …). QML
  calls all of them except those listed in E.
- `Theme.qml` is a QML singleton loaded through `qmldir`.
- `*Changed` signals are property notifiers.
- `tzdata` is needed for `zoneinfo` on Windows even though nothing imports it.
- `Pillow` is a development-only dependency for `make_icons.py`, which is correct.
- `CostModel.legacy_build20()` keeps the frozen research baseline reproducible. It goes only if you also archive
  `reproduce_baseline.py`.

---

## Recommended order

| Step | What | Size | Risk | Needs you? |
|---|---|---|---|---|
| 1 | E: dead functions, slots, properties, imports, `screenshots/`; B2, B3 | about −350 lines | very low | no |
| 2 | B1: refresh only on change; cache the key lookup | small | low | no |
| 3 | Tag `archive/research-2026-12`, then A1 + A2 + A3 in one commit; update the release-gate globs, `research/README.md` and the README test count | about −22k lines, about −250 tests | low (everything stays in the tag) | **yes**: confirms you're done with phase 5 and the investing pilot |
| 4 | D: the shared StarNet job runner; small duplicates | about −200 lines | medium (restart and idempotency paths); covered by tests | no |
| 5 | C1 + C2: quant gate/shadow and forward recorder, with their Performance panels | about −1k lines | low–medium (Performance page layout) | **yes**: removes visible panels |
| 6 | C3, C4: PDT guard, old-brand migration | about −300 lines | low | **yes** |
| 7 | F: split the large functions | 0 net | medium for `check_entry` | no |

Run the full suite after each step. Steps 1, 2, 4 and 7 touch app code, so each produces a new installer build.
Step 3 is research-only, so `packaging/app_changed.py` won't publish an installer for it.

Net effect if you do all of it:

- Non-test Python goes from about 36k to about 16k lines.
- The app package goes from 18.8k to about 15.5k lines.
- About 250 fewer test functions.
- The installer no longer contains research code.
