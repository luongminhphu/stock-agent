"""v2 DTOs for the statistics endpoints (/api/v2/stats/*).

Owner: api segment. Every response body (inside the ``Envelope``) has two layers:

* ``summary``: at most two plain Vietnamese sentences, checked again here with
  ``stats.language`` (sentence count + no forecast / buy-sell wording);
* ``detail``: the Vietnamese detail lines, then ``data``: typed numbers (n, period_start/end,
  P10/P50/P90, baseline ...). Returns, shares and percentiles are fractions (0.05 = +5%);
  money stays VND as a JSON number (Decimal is deferred, Q4).

``warnings`` carries the caveats (small sample, survivorship, estimated dates) and
``unavailable`` lists every part that could not be computed, with the Vietnamese reason
(``field`` is a dotted path such as ``"exit"`` or ``"pe.peers"``). When the whole analysis is
unavailable, ``data`` is ``null`` and ``summary`` is the reason.

The ``from_*`` mappers below copy fields from the ``src.stats`` result models one by one, so
internal fields never reach the client by accident.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.api.dto.common import MAX_QTY, MAX_STOCK_PRICE, Ticker
from src.api.dto.v2 import RequestModel
from src.stats.breadth import BreadthReport
from src.stats.common import Period, Quantiles, Unavailable
from src.stats.decisions import BenchmarkComparison, ClosedTrade, DecisionReport
from src.stats.drawdown import DrawdownReport
from src.stats.events import AbnormalReturns, EventStudyReport
from src.stats.extremes import ExtremesReport
from src.stats.language import check_plain_language, count_sentences
from src.stats.liquidity import ExitEstimate, ForeignRoom, LiquidityReport
from src.stats.portfolio import (
    BootstrapReport,
    ConcentrationReport,
    CorrelationReport,
    CrisisOutcome,
    CrisisReplayReport,
)
from src.stats.report import ConditionalReturns, Distribution, HorizonStats
from src.stats.seasonality import SeasonalityReport, SeasonBucket
from src.stats.valuation import FieldValuation, OwnHistory, PeerComparison, ValuationReport
from src.stats.volregime import VolRegimeReport

MAX_SUMMARY_SENTENCES = 2
MAX_TICKERS = 50
MAX_TRADES = 200
MAX_POSITION_VALUE = 1e13  # VND, far above any retail position


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── envelope body ────────────────────────────────────────────────────────────


class UnavailableOut(_Out):
    field: str
    reason: str


class StatsOut[T](_Out):
    summary: str
    detail: list[str]
    data: T | None
    warnings: list[str]
    unavailable: list[UnavailableOut]

    @field_validator("summary")
    @classmethod
    def _plain_summary(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("summary is empty")
        if count_sentences(v) > MAX_SUMMARY_SENTENCES:
            raise ValueError("summary has more than two sentences")
        return check_plain_language(v)


def unavailable_out(analysis: str, item: Unavailable) -> StatsOut[Any]:
    """Body for an analysis that could not be computed at all."""
    return StatsOut[Any](
        summary=_sentence(item.reason),
        detail=[],
        data=None,
        warnings=[],
        unavailable=[UnavailableOut(field=analysis, reason=item.reason)],
    )


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


class _Missing:
    """Collects ``Unavailable`` parts while mapping a report."""

    def __init__(self) -> None:
        self.items: list[UnavailableOut] = []

    def take[V](self, field: str, value: V | Unavailable) -> V | None:
        if isinstance(value, Unavailable):
            self.items.append(UnavailableOut(field=field, reason=value.reason))
            return None
        return value


# ── shared number blocks ─────────────────────────────────────────────────────


class QuantilesOut(_Out):
    n: int
    p10: float | None
    p50: float | None
    p90: float | None

    @classmethod
    def of(cls, q: Quantiles) -> QuantilesOut:
        return cls(n=q.n, p10=q.p10, p50=q.p50, p90=q.p90)


class DistributionOut(_Out):
    n: int
    hits: int  # strictly positive returns
    hit_rate: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None

    @classmethod
    def of(cls, d: Distribution) -> DistributionOut:
        return cls(
            n=d.n, hits=d.hits, hit_rate=d.hit_rate, p10=d.p10, p50=d.p50, p90=d.p90, mean=d.mean
        )


class HorizonOut(_Out):
    """Independent episodes after the condition vs every day of the same period (baseline)."""

    horizon: int  # trading sessions
    n_episodes: int
    n_days: int
    hits: int
    hit_rate: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None
    baseline: DistributionOut
    diff_p50: float | None
    diff_hit_rate: float | None
    small_sample: bool
    period_start: date | None
    period_end: date | None

    @classmethod
    def of(cls, h: HorizonStats) -> HorizonOut:
        return cls(
            horizon=h.horizon,
            n_episodes=h.n_episodes,
            n_days=h.n_days,
            hits=h.hits,
            hit_rate=h.hit_rate,
            p10=h.p10,
            p50=h.p50,
            p90=h.p90,
            mean=h.mean,
            baseline=DistributionOut.of(h.baseline),
            diff_p50=h.diff_p50,
            diff_hit_rate=h.diff_hit_rate,
            small_sample=h.small_sample,
            period_start=h.period_start,
            period_end=h.period_end,
        )


def _period(p: Period | None) -> dict[str, date | None]:
    return {"period_start": p.start if p else None, "period_end": p.end if p else None}


def _body[T](report: Any, data: T, missing: _Missing | None = None) -> StatsOut[T]:
    return StatsOut[T](
        summary=report.plain_summary(),
        detail=list(report.detail_lines()),
        data=data,
        warnings=list(report.warnings()),
        unavailable=missing.items if missing else [],
    )


# ── base rate ────────────────────────────────────────────────────────────────


class BaseRateData(_Out):
    ticker: str
    condition: dict[str, Any]
    condition_label: str
    default_condition: bool  # True when the request had no ``condition``
    horizons: list[HorizonOut]
    survivorship_bias: bool
    percentile_method: str


def from_baserate(
    r: ConditionalReturns, *, default_condition: bool, note: str | None = None
) -> StatsOut[BaseRateData]:
    data = BaseRateData(
        ticker=r.target,
        condition=r.condition.model_dump(mode="json"),
        condition_label=r.condition_label,
        default_condition=default_condition,
        horizons=[HorizonOut.of(h) for h in r.horizons],
        survivorship_bias=r.survivorship_bias,
        percentile_method=r.percentile_method,
    )
    body = _body(r, data)
    if note:
        body.detail.insert(0, note)
    return body


# ── drawdown ─────────────────────────────────────────────────────────────────


class DrawdownEpisodeOut(_Out):
    peak_date: date
    trough_date: date
    recovery_date: date | None
    depth: float
    sessions_to_trough: int
    recovery_sessions: int | None


class DrawdownData(_Out):
    ticker: str
    period_start: date | None
    period_end: date | None
    n_sessions: int
    current_drawdown: float
    running_high: float
    running_high_date: date
    current_percentile: float
    n_as_deep: int
    min_depth: float
    n_episodes: int
    n_recovered: int
    n_unrecovered: int
    recovery_sessions: QuantilesOut
    depth: QuantilesOut
    episodes: list[DrawdownEpisodeOut]


def from_drawdown(r: DrawdownReport) -> StatsOut[DrawdownData]:
    data = DrawdownData(
        ticker=r.ticker,
        **_period(r.period),
        n_sessions=r.n_sessions,
        current_drawdown=r.current_drawdown,
        running_high=r.running_high,
        running_high_date=r.running_high_date,
        current_percentile=r.current_percentile,
        n_as_deep=r.n_as_deep,
        min_depth=r.min_depth,
        n_episodes=len(r.episodes),
        n_recovered=r.n_recovered,
        n_unrecovered=r.n_unrecovered,
        recovery_sessions=QuantilesOut.of(r.recovery_sessions),
        depth=QuantilesOut.of(r.depth),
        episodes=[
            DrawdownEpisodeOut(
                peak_date=e.peak_date,
                trough_date=e.trough_date,
                recovery_date=e.recovery_date,
                depth=e.depth,
                sessions_to_trough=e.sessions_to_trough,
                recovery_sessions=e.recovery_sessions,
            )
            for e in r.episodes
        ],
    )
    return _body(r, data)


# ── volatility regime ────────────────────────────────────────────────────────


class RegimeOutcomeOut(_Out):
    regime: str  # thấp | bình thường | cao
    horizons: list[HorizonOut]


class VolRegimeData(_Out):
    ticker: str
    period_start: date | None
    period_end: date | None
    window: int
    current_vol: float  # annualised
    current_percentile: float
    regime: str
    n_history: int
    outcomes: list[RegimeOutcomeOut]


def from_vol_regime(r: VolRegimeReport) -> StatsOut[VolRegimeData]:
    data = VolRegimeData(
        ticker=r.ticker,
        **_period(r.period),
        window=r.window,
        current_vol=r.current_vol,
        current_percentile=r.current_percentile,
        regime=r.regime,
        n_history=r.n_history,
        outcomes=[
            RegimeOutcomeOut(regime=o.regime, horizons=[HorizonOut.of(h) for h in o.horizons])
            for o in r.outcomes
        ],
    )
    return _body(r, data)


# ── liquidity ────────────────────────────────────────────────────────────────


class ExitOut(_Out):
    position_value: float
    participation: float  # share of ADTV sold per session
    adtv_used: float
    sessions: int


class LiquidityData(_Out):
    ticker: str
    exchange: str
    period_start: date | None
    period_end: date | None
    adtv20: float | None  # VND
    adtv60: float | None
    exit: ExitOut | None
    price_limit: float  # daily band of the exchange (0.07 = ±7%)
    limit_sessions: int
    ceiling_sessions: int
    floor_sessions: int
    foreign_room_remaining: float | None


def from_liquidity(r: LiquidityReport) -> StatsOut[LiquidityData]:
    missing = _Missing()
    exit_: ExitEstimate | None = missing.take("exit", r.exit)
    room: ForeignRoom | None = missing.take("foreign_room", r.foreign_room)
    data = LiquidityData(
        ticker=r.ticker,
        exchange=r.exchange,
        **_period(r.period),
        adtv20=r.adtv20,
        adtv60=r.adtv60,
        exit=(
            ExitOut(
                position_value=exit_.position_value,
                participation=exit_.participation,
                adtv_used=exit_.adtv_used,
                sessions=exit_.sessions,
            )
            if exit_ is not None
            else None
        ),
        price_limit=r.limit,
        limit_sessions=r.limit_sessions,
        ceiling_sessions=r.ceiling_sessions,
        floor_sessions=r.floor_sessions,
        foreign_room_remaining=room.remaining_share if room is not None else None,
    )
    return _body(r, data, missing)


# ── seasonality ──────────────────────────────────────────────────────────────


class SeasonBucketOut(_Out):
    kind: Literal["month", "weekday"]
    key: int
    label: str
    n: int
    hits: int
    mean: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    p_value: float | None
    p_adjusted: float | None  # Benjamini-Hochberg
    significant: bool

    @classmethod
    def of(cls, b: SeasonBucket) -> SeasonBucketOut:
        return cls(
            kind=b.kind,
            key=b.key,
            label=b.label,
            n=b.n,
            hits=b.hits,
            mean=b.mean,
            p10=b.quantiles.p10,
            p50=b.quantiles.p50,
            p90=b.quantiles.p90,
            p_value=b.p_value,
            p_adjusted=b.p_adjusted,
            significant=b.significant,
        )


class SeasonalityData(_Out):
    ticker: str
    period_start: date | None
    period_end: date | None
    alpha: float
    test: str
    months: list[SeasonBucketOut]
    weekdays: list[SeasonBucketOut]


def from_seasonality(r: SeasonalityReport) -> StatsOut[SeasonalityData]:
    data = SeasonalityData(
        ticker=r.ticker,
        **_period(r.period),
        alpha=r.alpha,
        test=r.test,
        months=[SeasonBucketOut.of(b) for b in r.months],
        weekdays=[SeasonBucketOut.of(b) for b in r.weekdays],
    )
    return _body(r, data)


# ── valuation ────────────────────────────────────────────────────────────────


class OwnHistoryOut(_Out):
    period_start: date | None
    period_end: date | None
    percentile: float
    n_lower_or_equal: int
    n: int
    p10: float | None
    p50: float | None
    p90: float | None


class PeersOut(_Out):
    n_peers: int
    percentile: float
    n_lower_or_equal: int
    median: float
    missing_peers: list[str]


class ValuationFieldOut(_Out):
    field: str  # pe | pb
    current: float
    published_on: date
    own: OwnHistoryOut | None
    peers: PeersOut | None


class ValuationData(_Out):
    ticker: str
    as_of: date
    years: int
    estimated_publication: bool  # publication dates estimated as quarter end + 45 days
    fields: dict[str, ValuationFieldOut]


def from_valuation(r: ValuationReport) -> StatsOut[ValuationData]:
    missing = _Missing()
    fields: dict[str, ValuationFieldOut] = {}
    for name, value in r.fields.items():
        fv: FieldValuation | None = missing.take(name, value)
        if fv is None:
            continue
        own: OwnHistory | None = missing.take(f"{name}.own", fv.own)
        peers: PeerComparison | None = missing.take(f"{name}.peers", fv.peers)
        fields[name] = ValuationFieldOut(
            field=fv.field,
            current=fv.current,
            published_on=fv.published_on,
            own=(
                OwnHistoryOut(
                    **_period(own.period),
                    percentile=own.percentile,
                    n_lower_or_equal=own.n_lower_or_equal,
                    n=own.quantiles.n,
                    p10=own.quantiles.p10,
                    p50=own.quantiles.p50,
                    p90=own.quantiles.p90,
                )
                if own is not None
                else None
            ),
            peers=(
                PeersOut(
                    n_peers=peers.n_peers,
                    percentile=peers.percentile,
                    n_lower_or_equal=peers.n_lower_or_equal,
                    median=peers.median,
                    missing_peers=list(peers.missing_peers),
                )
                if peers is not None
                else None
            ),
        )
    data = ValuationData(
        ticker=r.ticker,
        as_of=r.as_of,
        years=r.years,
        estimated_publication=r.estimated_publication,
        fields=fields,
    )
    return _body(r, data, missing)


# ── event study ──────────────────────────────────────────────────────────────


class AbnormalOut(_Out):
    """Returns minus the market (VN-Index) over the same sessions."""

    n: int
    hits: int
    mean: float | None
    p10: float | None
    p50: float | None
    p90: float | None


class EventHorizonOut(_Out):
    horizon: int
    n_eligible: int
    returns: DistributionOut
    abnormal: AbnormalOut | None
    baseline: DistributionOut
    event_dates: list[date]


class EventData(_Out):
    ticker: str
    kind: str
    event_label: str
    period_start: date | None
    period_end: date | None
    n_events_input: int
    n_ignored_after_as_of: int
    horizons: list[EventHorizonOut]


def from_event_study(r: EventStudyReport, kind: str) -> StatsOut[EventData]:
    missing = _Missing()
    horizons: list[EventHorizonOut] = []
    for h in r.horizons:
        ab: AbnormalReturns | None = missing.take(f"horizons.{h.horizon}.abnormal", h.abnormal)
        horizons.append(
            EventHorizonOut(
                horizon=h.horizon,
                n_eligible=h.n_eligible,
                returns=DistributionOut.of(h.returns),
                abnormal=(
                    AbnormalOut(
                        n=ab.n,
                        hits=ab.hits,
                        mean=ab.mean,
                        p10=ab.quantiles.p10,
                        p50=ab.quantiles.p50,
                        p90=ab.quantiles.p90,
                    )
                    if ab is not None
                    else None
                ),
                baseline=DistributionOut.of(h.baseline),
                event_dates=list(h.event_dates),
            )
        )
    data = EventData(
        ticker=r.ticker,
        kind=kind,
        event_label=r.event_label,
        **_period(r.period),
        n_events_input=r.n_events_input,
        n_ignored_after_as_of=r.n_ignored_after_as_of,
        horizons=horizons,
    )
    return _body(r, data, missing)


# ── breadth ──────────────────────────────────────────────────────────────────


class BreadthData(_Out):
    universe: str
    tickers: list[str]
    period_start: date | None
    period_end: date | None
    n_days: int
    day: date
    n_tickers: int
    above_ma50: int
    n_ma50: int
    share_above_ma50: float | None
    above_ma200: int
    n_ma200: int
    share_above_ma200: float | None
    advances: int
    declines: int
    new_highs: int
    new_lows: int
    percentiles: dict[str, float | None]  # today's value vs the basket's own history
    survivorship_bias: bool


def from_breadth(r: BreadthReport) -> StatsOut[BreadthData]:
    d = r.today
    data = BreadthData(
        universe=r.universe,
        tickers=list(r.tickers),
        **_period(r.period),
        n_days=r.n_days,
        day=d.day,
        n_tickers=d.n_tickers,
        above_ma50=d.above_ma50,
        n_ma50=d.n_ma50,
        share_above_ma50=d.pct_above_ma50,
        above_ma200=d.above_ma200,
        n_ma200=d.n_ma200,
        share_above_ma200=d.pct_above_ma200,
        advances=d.advances,
        declines=d.declines,
        new_highs=d.new_highs,
        new_lows=d.new_lows,
        percentiles=dict(r.percentiles),
        survivorship_bias=r.survivorship_bias,
    )
    return _body(r, data)


# ── extremes ─────────────────────────────────────────────────────────────────


class ExtremeItemOut(_Out):
    name: str
    value: float
    is_percent: bool  # value is a fraction (return, distance, volatility)
    side: Literal["low", "high"]
    percentile: float
    p_low: float
    p_high: float
    n: int
    period_start: date | None
    period_end: date | None


class ExtremesData(_Out):
    as_of: date | None
    low: float
    high: float
    n_checked: int
    items: list[ExtremeItemOut]
    skipped: list[str]


def from_extremes(r: ExtremesReport) -> StatsOut[ExtremesData]:
    data = ExtremesData(
        as_of=r.as_of,
        low=r.low,
        high=r.high,
        n_checked=r.n_checked,
        items=[
            ExtremeItemOut(
                name=i.name,
                value=i.value,
                is_percent=i.is_percent,
                side=i.side,
                percentile=i.percentile,
                p_low=i.p_low,
                p_high=i.p_high,
                n=i.n,
                **_period(i.period),
            )
            for i in r.items
        ],
        skipped=list(r.skipped),
    )
    return _body(r, data)


# ── portfolio ────────────────────────────────────────────────────────────────


class PairOut(_Out):
    a: str
    b: str
    value: float


class CorrelationOut(_Out):
    tickers: list[str]
    matrix: list[list[float]]
    n_days: int
    period_start: date | None
    period_end: date | None
    highest_pair: PairOut | None
    mean_pairwise: float | None


class ConcentrationOut(_Out):
    sector_shares: dict[str, float]
    hhi: float
    effective_sectors: float
    top_sector: str
    top_share: float
    unclassified: list[str]


class BootstrapHorizonOut(_Out):
    horizon: int
    p5: float
    p50: float
    p95: float
    n_loss: int
    n_paths: int
    n_independent_windows: int


class BootstrapOut(_Out):
    tickers: list[str]
    period_start: date | None
    period_end: date | None
    n_days: int
    block: int
    seed: int
    horizons: list[BootstrapHorizonOut]


class CrisisOut(_Out):
    key: str
    label: str
    start: date
    end: date
    max_drawdown: float | None
    total_return: float | None
    n_sessions: int | None
    proxied: dict[str, str]  # holding -> proxy used (VN-Index) when it had no history


class PortfolioData(_Out):
    weights: dict[str, float]  # share of the total value (fractions)
    correlation: CorrelationOut | None
    concentration: ConcentrationOut | None
    bootstrap: BootstrapOut | None
    crisis: list[CrisisOut] | None


def from_portfolio(
    weights: dict[str, float],
    correlation: CorrelationReport | Unavailable,
    concentration: ConcentrationReport | Unavailable,
    bootstrap: BootstrapReport | Unavailable,
    crisis: CrisisReplayReport | Unavailable,
) -> StatsOut[PortfolioData]:
    """Summary: the first available of bootstrap, crisis replay, sector concentration; the
    other parts' summaries open ``detail``."""
    missing = _Missing()
    corr: CorrelationReport | None = missing.take("correlation", correlation)
    conc: ConcentrationReport | None = missing.take("concentration", concentration)
    boot: BootstrapReport | None = missing.take("bootstrap", bootstrap)
    replay: CrisisReplayReport | None = missing.take("crisis", crisis)
    total = sum(weights.values()) or 1.0
    crisis_out: list[CrisisOut] | None = None
    if replay is not None:
        crisis_out = []
        for res in replay.results:
            outcome: CrisisOutcome | None = missing.take(f"crisis.{res.window.key}", res.outcome)
            crisis_out.append(
                CrisisOut(
                    key=res.window.key,
                    label=res.window.label,
                    start=res.window.start,
                    end=res.window.end,
                    max_drawdown=outcome.max_drawdown if outcome else None,
                    total_return=outcome.total_return if outcome else None,
                    n_sessions=outcome.n_sessions if outcome else None,
                    proxied=dict(outcome.proxied) if outcome else {},
                )
            )
    data = PortfolioData(
        weights={t: v / total for t, v in weights.items()},
        correlation=(
            CorrelationOut(
                tickers=list(corr.tickers),
                matrix=[list(row) for row in corr.matrix],
                n_days=corr.n_days,
                **_period(corr.period),
                highest_pair=(
                    PairOut(
                        a=corr.highest_pair[0], b=corr.highest_pair[1], value=corr.highest_pair[2]
                    )
                    if corr.highest_pair
                    else None
                ),
                mean_pairwise=corr.mean_pairwise,
            )
            if corr is not None
            else None
        ),
        concentration=(
            ConcentrationOut(
                sector_shares=dict(conc.sector_shares),
                hhi=conc.hhi,
                effective_sectors=conc.effective_sectors,
                top_sector=conc.top_sector,
                top_share=conc.top_share,
                unclassified=list(conc.unclassified),
            )
            if conc is not None
            else None
        ),
        bootstrap=(
            BootstrapOut(
                tickers=list(boot.tickers),
                **_period(boot.period),
                n_days=boot.n_days,
                block=boot.block,
                seed=boot.seed,
                horizons=[
                    BootstrapHorizonOut(
                        horizon=h.horizon,
                        p5=h.p5,
                        p50=h.p50,
                        p95=h.p95,
                        n_loss=h.n_loss,
                        n_paths=h.n_paths,
                        n_independent_windows=h.n_independent_windows,
                    )
                    for h in boot.horizons
                ],
            )
            if boot is not None
            else None
        ),
        crisis=crisis_out,
    )
    parts: list[Any] = [p for p in (boot, replay, conc, corr) if p is not None]
    detail: list[str] = []
    warnings: list[str] = []
    for i, part in enumerate(parts):
        if i > 0:
            detail.append(part.plain_summary())
    for part in parts:
        detail.extend(part.detail_lines())
        warnings.extend(w for w in part.warnings() if w not in warnings)
    if parts:
        head = parts[0].plain_summary()
    else:
        head = "Chưa tính được phân tích nào cho danh mục này."
    return StatsOut[PortfolioData](
        summary=head, detail=detail, data=data, warnings=warnings, unavailable=missing.items
    )


# ── decisions ────────────────────────────────────────────────────────────────


class BenchmarkOut(_Out):
    benchmark: str
    n_trades: int
    n_excluded: int
    invested: float
    trades_pnl: float
    benchmark_pnl: float
    trades_return: float
    benchmark_return: float

    @classmethod
    def of(cls, b: BenchmarkComparison) -> BenchmarkOut:
        return cls(
            benchmark=b.benchmark,
            n_trades=b.n_trades,
            n_excluded=b.n_excluded,
            invested=b.invested,
            trades_pnl=b.trades_pnl,
            benchmark_pnl=b.benchmark_pnl,
            trades_return=b.trades_return,
            benchmark_return=b.benchmark_return,
        )


class DecisionsData(_Out):
    period_start: date | None
    period_end: date | None
    n_trades: int
    wins: int
    win_rate: float
    expectancy: float  # VND per trade
    expectancy_return: float
    avg_win: float | None
    avg_loss: float | None
    avg_hold_winners: float | None  # calendar days
    avg_hold_losers: float | None
    disposition_effect: bool  # losers held longer than winners
    benchmarks: list[BenchmarkOut]  # same cash flows into VN-Index, then E1VFVN30


def from_decisions(
    r: DecisionReport, etf: BenchmarkComparison | Unavailable, etf_symbol: str
) -> StatsOut[DecisionsData]:
    missing = _Missing()
    index_cmp: BenchmarkComparison | None = missing.take("benchmarks.index", r.benchmark)
    etf_cmp: BenchmarkComparison | None = missing.take(f"benchmarks.{etf_symbol}", etf)
    data = DecisionsData(
        **_period(r.period),
        n_trades=r.n_trades,
        wins=r.wins,
        win_rate=r.win_rate,
        expectancy=r.expectancy,
        expectancy_return=r.expectancy_return,
        avg_win=r.avg_win,
        avg_loss=r.avg_loss,
        avg_hold_winners=r.avg_hold_winners,
        avg_hold_losers=r.avg_hold_losers,
        disposition_effect=r.disposition_effect,
        benchmarks=[BenchmarkOut.of(b) for b in (index_cmp, etf_cmp) if b is not None],
    )
    return _body(r, data, missing)


# ── requests ─────────────────────────────────────────────────────────────────


class PortfolioIn(RequestModel):
    """``holdings``: ticker -> market value (VND, > 0). At most 50 tickers."""

    holdings: dict[Ticker, float] = Field(min_length=1, max_length=MAX_TICKERS)

    @field_validator("holdings")
    @classmethod
    def _positive(cls, v: dict[str, float]) -> dict[str, float]:
        for value in v.values():
            if not (0 < value <= MAX_POSITION_VALUE):
                raise ValueError("Giá trị vị thế phải lớn hơn 0 và không quá 10.000 tỷ đồng.")
        return v


class TradeIn(RequestModel):
    ticker: Ticker
    side: Literal["long", "short"] = "long"
    entry_date: date
    exit_date: date
    entry_price: float = Field(gt=0, le=MAX_STOCK_PRICE)
    exit_price: float = Field(gt=0, le=MAX_STOCK_PRICE)
    qty: float = Field(gt=0, le=MAX_QTY)
    fees: float = Field(default=0.0, ge=0, le=MAX_POSITION_VALUE)

    @model_validator(mode="after")
    def _ordered(self) -> TradeIn:
        if self.exit_date < self.entry_date:
            raise ValueError("Ngày đóng lệnh phải từ ngày mở lệnh trở đi.")
        return self

    def to_closed_trade(self) -> ClosedTrade:
        return ClosedTrade(
            ticker=self.ticker,
            side=self.side,
            entry_date=self.entry_date,
            exit_date=self.exit_date,
            entry_price=self.entry_price,
            exit_price=self.exit_price,
            qty=self.qty,
            fees=self.fees,
        )


class DecisionsIn(RequestModel):
    trades: list[TradeIn] = Field(min_length=1, max_length=MAX_TRADES)
