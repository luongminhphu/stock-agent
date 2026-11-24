"""v2 DTOs for screen endpoints (/api/v2/screens/*). Ratios are fractions (0.64)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceOut(_Out):
    episodes: int  # independent precedent episodes (main horizon, 60 sessions)
    wins: int | None  # episodes with a profit — the natural frequency "wins/episodes"
    win_prob: float | None  # shrunk toward the ticker's base rate
    base_win: float | None
    edge: float | None
    median: float | None
    p10: float | None
    p90: float | None
    typical_drawdown: float | None
    confidence: str  # cao | trung_binh | thap | khong_du
    suggestion: str  # NGHIENG_MUA | NGHIENG_TRANH | TRUNG_TINH | KHONG_DU_TIEN_LE


class PlanOut(_Out):
    id: int
    light: str | None  # xanh | vang | do | xam | None (not checked yet)
    summary: str | None
    checked_at: datetime | None
    stop_price: float | None
    target_price: float | None


class StoryEvidenceOut(_Out):
    n: int
    wins: int | None
    last_date: date | None
    worst_dip: float | None
    small_sample: bool


class StoryOut(_Out):
    kind: str
    headline: str
    evidence: StoryEvidenceOut | None
    personal: bool
    numbers: dict[str, float | int | str | None]


class BoardRowOut(_Out):
    ticker: str
    held: bool
    watched: bool
    qty: float | None
    avg_cost: float | None
    price: float | None
    market_value: float | None
    weight: float | None  # share of portfolio value
    pnl: float | None  # vs average cost
    evidence: EvidenceOut
    drawdown_flag: str | None  # binh_thuong | sau_hon_tien_le
    state: dict[str, str]
    plan: PlanOut | None
    evidence_error: bool
    stories: list[StoryOut] = []


class PlanLightCounts(_Out):
    xanh: int
    vang: int
    do: int
    none: int


class BoardSummaryOut(_Out):
    holdings: int
    watchlist_only: int
    portfolio_value: float
    weighted_win_prob: float | None
    holdings_wins: int | None
    holdings_episodes: int | None
    plan_lights: PlanLightCounts
    abnormal_drawdowns: list[str]
    insufficient: list[str]


class BoardScreenOut(_Out):
    summary: BoardSummaryOut
    rows: list[BoardRowOut]


# ── ticker screen ────────────────────────────────────────────────────────────


class QuoteOut(_Out):
    price: float
    change: float
    change_ratio: float
    ref: float
    ceiling: float
    floor: float
    at: datetime


class StateItemOut(_Out):
    key: str
    label: str
    matched: bool  # used to find the precedents (others were dropped for lack of data)


class HorizonOut(_Out):
    horizon: int
    episodes: int
    wins: int | None
    win_prob: float
    prob_low: float
    prob_high: float
    base_win: float
    median: float | None
    p10: float | None
    p90: float | None
    typical_drawdown: float | None


class EpisodeOut(_Out):
    entry_date: date
    ret: float  # main-horizon (60-session) return of that episode


class PathOut(_Out):
    stop_pct: float | None
    target_pct: float | None
    episodes: int
    target_first: float | None
    stop_first: float | None
    neither: float | None


class TickerEvidenceOut(_Out):
    as_of: date
    state: list[StateItemOut]
    suggestion: str
    confidence: str
    horizons: list[HorizonOut]
    episodes: list[EpisodeOut]
    path: PathOut | None
    notes: list[str]


class CandleOut(_Out):
    date: date
    close: float


class StoredRuleOut(_Out):
    """A stored quantitative invalidation rule ("khi nào tôi sai?") as written."""

    label: str
    condition: dict[str, Any] | None  # stats.conditions JSON, discriminated by "type"


class RuleCheckOut(_Out):
    """Today's status of one invalidation rule (thesis.invalidation_rules.RuleCheck)."""

    label: str
    source: Literal["rule", "assumption"]
    quantified: bool
    status: Literal["triggered", "not_triggered", "unknown", "unquantified"]
    summary: str
    detail: list[str]


class TickerPlanOut(_Out):
    id: int
    title: str | None
    light: str | None
    summary: str | None
    reasons: list[str]
    entry_price: float | None
    stop_price: float | None
    target_price: float | None
    review_by: date | None
    checked_at: datetime | None
    invalidation_rules: list[StoredRuleOut] = []
    # Ticker screen only, when rules are stored and the stats service is wired; else null.
    invalidation: list[RuleCheckOut] | None = None


class PositionOut(_Out):
    qty: float
    avg_cost: float | None
    market_value: float | None
    pnl: float | None


class JournalItemOut(_Out):
    id: int
    type: str  # BUY | SELL | HOLD | ADD | REDUCE
    at: datetime
    price: float | None
    quantity: int | None
    rationale: str
    verdict: str | None  # CORRECT | INCORRECT | MIXED | None (not evaluated yet)
    pnl: float | None


class TickerScreenOut(_Out):
    ticker: str
    name: str | None
    exchange: str | None
    quote: QuoteOut | None
    evidence: TickerEvidenceOut | None
    candles: list[CandleOut]
    plan: TickerPlanOut | None
    position: PositionOut | None
    journal: list[JournalItemOut]
    stories: list[StoryOut] = []
    watched: bool = False


# ── today screen ─────────────────────────────────────────────────────────────


class BriefExtremeOut(_Out):
    """One metric at an extreme percentile of its own history (read from the stored line).

    ``line`` is always the full deterministic sentence; the other fields are None when the
    line could not be read back (render ``line`` then).
    """

    line: str
    ticker: str | None  # VNINDEX for VN-Index
    metric: str | None  # "VN-Index lợi nhuận 20 phiên"
    value: str | None  # display string, already formatted ("−8,5%", "2,10 lần")
    side: Literal["low", "high"] | None  # low = <= P5, high = >= P95
    band: Literal["≤P5", "≥P95"] | None
    frequency: str | None  # "chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này hoặc thấp hơn"
    n: int | None  # sessions of history
    period: str | None  # "từ 01/2016 đến 11/2026"


class BriefOut(_Out):
    id: int | None
    phase: str | None
    created_at: datetime | None
    headline: str
    summary: str
    format: Literal["extremes", "legacy"]  # extremes = built since PR 2F
    summary_source: Literal["ai", "rules"] | None  # ai = headline/summary are the AI reading
    extremes: list[BriefExtremeOut]
    sentiment: str | None  # legacy snapshots only; None for new briefs (no market lean)
    key_movers: list[str]
    watchlist_alerts: list[str]
    action_items: list[str]


class AttentionOut(_Out):
    kind: str  # triggered_alert | overdue_review | upcoming_catalyst | stop_loss_*
    ticker: str
    message: str
    urgency: str  # critical | high | medium
    at: datetime


class PlanLightRowOut(_Out):
    ticker: str
    id: int
    light: str | None
    summary: str | None
    checked_at: datetime | None


class TodayDecisionOut(JournalItemOut):
    ticker: str


class TodayScreenOut(_Out):
    phase: str  # morning | session | eod
    brief: BriefOut | None
    attention: list[AttentionOut]
    plans: list[PlanLightRowOut]
    decisions: list[TodayDecisionOut]


# ── market screen ────────────────────────────────────────────────────────────


class IndexOut(_Out):
    symbol: str
    label: str
    price: float
    change: float
    change_ratio: float
    at: datetime


class MoodOut(_Out):
    bias: str | None
    green_ratio: float | None
    scanned_at: str | None


class HeatCellOut(_Out):
    ticker: str
    price: float
    change_ratio: float
    ceiling: bool
    floor: bool


class HeatGroupOut(_Out):
    sector: str
    avg_change: float
    cells: list[HeatCellOut]


class CatalystOut(_Out):
    id: int | None
    ticker: str
    description: str
    expected_date: date | None
    days_until: int | None


class MarketScreenOut(_Out):
    indices: list[IndexOut]
    mood: MoodOut | None
    heatmap: list[HeatGroupOut]
    catalysts: list[CatalystOut]
    stories: list[StoryOut] = []


# ── derivatives screen ───────────────────────────────────────────────────────


class ContractOut(_Out):
    series: str
    code: str
    expiry: date
    days_to_expiry: int
    price: float | None
    basis: float | None


class BasisOut(_Out):
    current: float | None
    samples: int
    median: float | None
    p10: float | None
    p90: float | None
    percentile_of_current: float | None


class BookRowOut(_Out):
    id: int
    contract_code: str
    side: str
    qty: int
    entry_price: float
    mark_price: float | None
    unrealized_pnl: float | None
    initial_margin: float | None
    pnl_on_margin: float | None
    days_to_expiry: int | None
    roll_warning: bool
    purpose: str | None


class HedgeHoldingOut(_Out):
    ticker: str
    market_value: float
    weight: float
    beta: float | None


class HedgeOut(_Out):
    portfolio_value: float
    portfolio_beta: float
    beta_exposure: float
    hedge_ratio: float
    contract_code: str
    futures_price: float
    price_is_index_proxy: bool
    contracts_to_short: int
    hedged_value: float
    margin_required: float
    basis_points: float | None
    basis_cost: float | None
    holdings: list[HedgeHoldingOut]
    missing_beta: list[str]


class DerivativesScreenOut(_Out):
    vn30: float | None
    contracts: list[ContractOut]
    basis: BasisOut | None
    vn30_evidence: TickerEvidenceOut | None
    book: list[BookRowOut]
    book_unrealized_pnl: float
    book_margin: float
    hedge: HedgeOut | None
    stories: list[StoryOut] = []


# ── plans screen ─────────────────────────────────────────────────────────────


class PlanRowOut(TickerPlanOut):
    ticker: str


class JournalRowOut(JournalItemOut):
    ticker: str
    lesson: str | None


class DecisionTallyOut(_Out):
    evaluated: int
    correct: int
    incorrect: int
    mixed: int
    pending: int


class AccuracyOut(_Out):
    verdict: str  # ai_edge | self_edge | mixed | low_adoption | insufficient | empty
    headline: str
    detail: str
    days: int | None
    pretrade_evaluated: int | None
    pretrade_followed: int | None
    pretrade_ignored: int | None


class DecisionPeriodOut(_Out):
    start: date
    end: date


class DecisionBenchmarkOut(_Out):
    """The same cash flows (buy date → sell date) put into a benchmark instead."""

    name: str  # VN-Index | E1VFVN30
    available: bool
    reason: str | None  # Vietnamese, when not available
    n_trades: int
    n_excluded: int
    invested: float | None  # VND
    trades_pnl: float | None  # VND
    benchmark_pnl: float | None  # VND
    trades_return: float | None  # fraction
    benchmark_return: float | None  # fraction


class DecisionStatsOut(_Out):
    """Decision log of real closed trades (FIFO), ``readmodel.decision_stats``."""

    available: bool
    summary: str  # <= 2 plain sentences
    detail: list[str]
    warnings: list[str]
    n: int  # closed trades
    wins: int
    frequency: str | None  # "x/n lệnh có lãi"
    win_rate: float | None  # fraction
    expectancy: float | None  # VND per trade
    expectancy_return: float | None  # fraction per trade
    avg_win: float | None  # VND
    avg_loss: float | None  # VND
    avg_hold_winners_days: float | None  # calendar days
    avg_hold_losers_days: float | None
    losers_held_longer: bool | None
    period: DecisionPeriodOut | None
    benchmarks: list[DecisionBenchmarkOut]  # [VN-Index, E1VFVN30] when available
    unmatched_sell_qty: float


class PlansScreenOut(_Out):
    plans: list[PlanRowOut]
    journal: list[JournalRowOut]
    tally: DecisionTallyOut
    accuracy: AccuracyOut | None
    # Absent from the readmodel without a stats service; null when the panel failed
    # (then "decision_stats" is in meta.partial).
    decision_stats: DecisionStatsOut | None = None
