"""Local settings (JSON on disk). Secrets are NOT stored here — see credentials.py."""
from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from . import paths

log = logging.getLogger(__name__)

STRATEGY_IDS = ("momentum", "trend", "orb", "vwap", "volume_breakout")


class RiskSettings(BaseModel):
    """Deterministic safety rules. Dollar amounts are stated at the starting capital and
    scale with the account when reinvesting (see sizing.py)."""

    starting_capital: float = Field(100.0, gt=0)
    max_position_usd: float = Field(20.0, gt=0)
    max_positions: int = Field(2, ge=1, le=20)
    daily_loss_limit_usd: float = Field(2.0, gt=0)
    max_risk_per_trade_pct: float = Field(1.0, gt=0, le=10)
    default_stop_pct: float = Field(1.5, gt=0, le=20)
    min_stop_pct: float = Field(0.4, gt=0, le=20)
    max_stop_pct: float = Field(3.0, gt=0, le=20)
    max_spread_bps: float = Field(30.0, gt=0)
    max_data_age_seconds: int = Field(90, ge=5)
    no_entries_first_minutes: int = Field(5, ge=0)
    last_entry_minutes_before_close: int = Field(30, ge=0)
    flatten_minutes_before_close: int = Field(10, ge=1)
    max_trades_per_day: int = Field(10, ge=1)
    symbol_cooldown_minutes: int = Field(20, ge=0)
    max_consecutive_losses: int = Field(3, ge=1)
    min_price: float = Field(5.0, ge=0)
    max_price: float = Field(1500.0, gt=0)
    min_order_usd: float = Field(1.0, gt=0)
    close_positions_on_daily_limit: bool = False
    # auto (default) = follow the broker. Every Alpaca account is a margin account; under $2,000 equity it is
    #   a "limited margin" account with 1x buying power (= cash), in which proceeds of a sale can be reused
    #   the same day before they settle (Alpaca covers the T+1 float; no good-faith violations). Spending is
    #   still capped by the cash actually in the account AND the broker's buying power, so it never borrows.
    # conservative = only spend settled cash (for a true cash account elsewhere; limits re-entries per day).
    # "broker" is the old name for auto.
    settlement_mode: Literal["auto", "conservative", "broker"] = "auto"
    # live only: a position with no broker-confirmed stop for this long is sold (always on in live mode)
    unprotected_live_exit_minutes: float = Field(10.0, ge=1, le=60)
    # Legacy FINRA pattern-day-trader guard. The PDT rule was retired on 2026-06-04
    # (Alpaca moved to the intraday-margin framework), so this is off by default.
    pdt_guard: bool = False
    reduce_size_after_losses: bool = True
    close_leftover_positions_at_open: bool = True
    entry_order_type: Literal["limit", "market"] = "limit"
    limit_offset_bps: float = Field(10.0, ge=0, le=100)
    entry_timeout_seconds: int = Field(45, ge=5)


class CompoundingSettings(BaseModel):
    mode: Literal["reinvest", "fixed"] = "reinvest"
    fixed_allocation_usd: float = Field(100.0, gt=0)


class AISettings(BaseModel):
    # rules = ranked quantitative strategies decide alone; ai_confirm = AI must approve each ranked pick;
    # ai_select = AI chooses one (or none) from the ranked shortlist.
    # Default is "rules": in testing the language model approved every pick and added nothing measurable
    # (research/runs/2026-11-06-round1). AI modes stay available as PAPER experiments; in live mode a
    # language model never authorizes a trade (see effective_decision_mode).
    decision_mode: Literal["rules", "ai_confirm", "ai_select"] = "rules"
    provider: Literal["ollama", "anthropic"] = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high"] = "low"
    min_confidence: float = Field(0.6, ge=0, le=1)
    monthly_budget_usd: float = Field(5.0, ge=0)
    timeout_seconds: float = Field(60.0, ge=5)
    review_open_positions: bool = True
    review_interval_minutes: int = Field(10, ge=1)
    recheck_cooldown_minutes: int = Field(10, ge=1)
    max_calls_per_hour: int = Field(60, ge=1)
    max_signal_age_seconds: int = Field(30, ge=10)   # research: answers slower than 30 s are acted on too late
    max_price_drift_pct: float = Field(0.5, gt=0)


class QuantSettings(BaseModel):
    """The statistical model (stockpilot/quant). It records a prediction for every candidate (shadow). It can
    only ever BLOCK paper entries, and only when its model card passed the pre-registered checks."""
    shadow: bool = True
    forward_ledger: bool = True      # record every candidate + its later outcome (research/forward.py)
    gate_paper_entries: bool = False
    min_expected_net_pct: float = Field(0.0, ge=-1, le=5)
    min_win_probability: float = Field(0.5, ge=0, le=1)


class StarNetSettings(BaseModel):
    """Shadow-only news check by a StarNet research agent (stockpilot/starnet). Paper mode only. It records a
    KEEP / SKIP / UNKNOWN answer next to each paper buy and never changes an order."""
    enabled: bool = False
    address: str = "auto"            # "auto" = find the StarNet desktop app on this computer; or http://127.0.0.1:PORT
    agent: str = "starnet-agent"     # StarNet's generic agent, or the name of one agent on your StarNet roster
    max_requests_per_day: int = Field(10, ge=1, le=200)
    timeout_seconds: int = Field(600, ge=30, le=3600)
    max_news_age_days: int = Field(7, ge=1, le=90)
    # StarNet reports tokens, not dollars. "unknown" keeps the cost visible as unknown.
    cost_mode: Literal["unknown", "per_token", "free"] = "unknown"
    input_usd_per_mtok: float = Field(0.0, ge=0)
    output_usd_per_mtok: float = Field(0.0, ge=0)


class SectorSettings(BaseModel):
    """Premarket sector agents (stockpilot/sectors). PAPER mode only, with its own separately tracked portfolio.
    Three StarNet research agents (semiconductors, banks, airlines) research before the open; a lead agent picks up
    to two names at the open. Uses the StarNet connection, key and cost settings above."""
    enabled: bool = False
    research_time_et: str = "08:30"        # research starts (New York time) on trading days
    brief_deadline_et: str = "09:20"       # briefs received after this are shown as late and not used
    lead_window_minutes: int = Field(20, ge=2, le=120)   # the lead must answer within this long after the open
    starting_capital: float = Field(100.0, gt=0)          # the sector portfolio's own paper money
    max_names: int = Field(2, ge=1, le=2)
    max_source_age_hours: int = Field(96, ge=12, le=24 * 30)
    # optional: the name of a StarNet roster agent to run each desk on (blank = StockPilot's own persistent
    # StarNet agent for that desk, created automatically on first use)
    semis_agent: str = ""
    banks_agent: str = ""
    airlines_agent: str = ""
    lead_agent: str = ""


def effective_decision_mode(mode: str, broker_mode: str) -> str:
    """A language model gets no trade authority with real money until it has shown measurable value."""
    return "rules" if broker_mode == "live" else mode


class StrategySettings(BaseModel):
    enabled: dict[str, bool] = Field(default_factory=lambda: {s: True for s in STRATEGY_IDS})
    # In paper/demo, unvalidated strategies may trade to collect forward-test evidence.
    # Live trading ALWAYS requires backtest evidence.
    paper_allow_unvalidated: bool = True
    min_signal_score: float = Field(0.55, ge=0, le=1)


class AutomationSettings(BaseModel):
    autopilot: bool = True
    minimize_to_tray: bool = True
    launch_at_login: bool = False
    keep_awake_during_market: bool = True
    start_minimized: bool = False
    notify_trades: bool = True
    notify_decisions: bool = True
    notify_errors: bool = True
    notify_risk: bool = True


class DataSettings(BaseModel):
    feed: Literal["iex", "sip"] = "iex"
    universe_size: int = Field(400, ge=20, le=600)
    hotlist_size: int = Field(20, ge=3, le=60)
    full_scan_seconds: int = Field(60, ge=15)
    hot_scan_seconds: int = Field(15, ge=5)
    requests_per_minute: int = Field(180, ge=10)
    monthly_data_cost_usd: float = Field(0.0, ge=0)


class LiveAuthorization(BaseModel):
    authorized_at: str
    phrase: str
    acknowledgements: list[str]
    limits: dict[str, float]


class BrokerSettings(BaseModel):
    mode: Literal["demo", "paper", "live"] = "demo"
    live_authorization: Optional[LiveAuthorization] = None


class WindowSettings(BaseModel):
    x: Optional[int] = None
    y: Optional[int] = None
    width: int = 1380
    height: int = 880
    maximized: bool = False
    page: int = 0


class DemoSettings(BaseModel):
    speed: float = Field(1.0, ge=0.25, le=60)
    seed: int = 7


class AppSettings(BaseModel):
    schema_version: int = 3
    risk: RiskSettings = Field(default_factory=RiskSettings)
    quant: QuantSettings = Field(default_factory=QuantSettings)
    starnet: StarNetSettings = Field(default_factory=StarNetSettings)
    sectors: SectorSettings = Field(default_factory=SectorSettings)
    compounding: CompoundingSettings = Field(default_factory=CompoundingSettings)
    ai: AISettings = Field(default_factory=AISettings)
    strategies: StrategySettings = Field(default_factory=StrategySettings)
    automation: AutomationSettings = Field(default_factory=AutomationSettings)
    data: DataSettings = Field(default_factory=DataSettings)
    broker: BrokerSettings = Field(default_factory=BrokerSettings)
    window: WindowSettings = Field(default_factory=WindowSettings)
    demo: DemoSettings = Field(default_factory=DemoSettings)
    first_run_done: bool = False

    def copy_deep(self) -> "AppSettings":
        return AppSettings.model_validate(self.model_dump())


# ---------------------------------------------------------------- persistence

def load_settings(path: Path | None = None) -> AppSettings:
    path = path or paths.settings_file()
    if not path.exists():
        return AppSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and int(data.get("schema_version", 1)) < 2:
            # v1 defaulted to settled-cash-only sizing, which needlessly blocked re-using same-day sale
            # proceeds on Alpaca's limited-margin accounts; nobody chose it deliberately, so move to auto.
            risk = data.get("risk") or {}
            if risk.get("settlement_mode", "conservative") == "conservative":
                risk["settlement_mode"] = "auto"
                data["risk"] = risk
            data["schema_version"] = 2
        if isinstance(data, dict) and int(data.get("schema_version", 1)) < 3:
            # v2 defaulted to "AI confirms each pick". The 3B model approved 72 of 72 picks and added
            # nothing, so the untouched default moves to rules + ranker (AI still explains/reviews).
            ai = data.get("ai") or {}
            if ai.get("decision_mode", "ai_confirm") == "ai_confirm":
                ai["decision_mode"] = "rules"
                data["ai"] = ai
            data["schema_version"] = 3
        return AppSettings.model_validate(data)
    except (ValidationError, json.JSONDecodeError, OSError) as exc:
        backup = path.with_suffix(f".broken-{datetime.now():%Y%m%d%H%M%S}.json")
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        log.error("settings file unreadable (%s); backed up to %s and using defaults", exc, backup)
        return AppSettings()


def save_settings(settings: AppSettings, path: Path | None = None) -> None:
    path = path or paths.settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = settings.model_dump_json(indent=2)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------------------------------------------------------- live authorization

# Fields where a larger number means more risk.
_RISKIER_IF_LARGER = (
    "max_position_usd",
    "max_positions",
    "daily_loss_limit_usd",
    "max_risk_per_trade_pct",
    "max_stop_pct",
    "max_trades_per_day",
    "max_consecutive_losses",
    "max_spread_bps",
    "max_data_age_seconds",
)

LIVE_PHRASE = "i authorize real-money trading"
LIVE_ACKS = (
    "i understand this can lose real money and profits are not guaranteed",
    "i reviewed my paper-trading results",
    "i understand stop-loss orders and daily limits do not guarantee a maximum loss",
    "i understand the app only trades while my computer is awake and online",
)


def limits_snapshot(risk: RiskSettings) -> dict[str, float]:
    snap = {k: float(getattr(risk, k)) for k in _RISKIER_IF_LARGER}
    snap["settlement_broker"] = 0.0 if risk.settlement_mode == "conservative" else 1.0
    return snap


def authorize_live(settings: AppSettings, phrase: str, acknowledgements: list[str]) -> tuple[bool, str]:
    if phrase.strip().lower() != LIVE_PHRASE:
        return False, f'type exactly: "{LIVE_PHRASE}"'
    missing = [a for a in LIVE_ACKS if a not in acknowledgements]
    if missing:
        return False, "please confirm every statement before enabling live trading"
    settings.broker.live_authorization = LiveAuthorization(
        authorized_at=datetime.now(timezone.utc).isoformat(),
        phrase=LIVE_PHRASE,
        acknowledgements=list(acknowledgements),
        limits=limits_snapshot(settings.risk),
    )
    return True, "live trading authorized"


def live_authorization_status(settings: AppSettings) -> tuple[bool, str]:
    auth = settings.broker.live_authorization
    if auth is None:
        return False, "live trading has not been authorized"
    current = limits_snapshot(settings.risk)
    for key, value in current.items():
        if value > auth.limits.get(key, float("-inf")) + 1e-12:
            return False, f"risk setting '{key}' was raised after authorization — re-authorize to continue"
    return True, f"authorized {auth.authorized_at[:10]}"
