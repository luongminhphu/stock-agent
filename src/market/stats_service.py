"""StatsService: load market data, run ``src.stats``, cache the result.

The one entry point for statistics (``docs/plans/stats-features-step2.md``, PR 2B): later
adapters (api, bot, thesis, briefing) call this service and never assemble frames themselves.

Data:
    - Daily candles through the OHLCV source (``OHLCVService`` backed by the persistent VCI
      candle store): ``history_days`` (default ~10 years) per ticker; the crisis replay reads
      back to 2007 (VCI's gap-chart returns VN-Index from 2004-01-05, most stocks from their
      listing, E1VFVN30 from 2016). Prices are VCI-adjusted; ``cross_check`` against
      ``market_corporate_actions`` turns into data warnings on the base rate.
    - VN-Index (``VNINDEX``) is the market frame for regimes, market-adjusted event returns,
      the decision benchmark and the proxy for holdings without history in a crisis window.
    - Fundamentals: P/E and EPS growth by estimated publication date (quarter end + 45 days,
      ``market.fundamentals``) as point-in-time data. No P/B source yet -> P/B is
      ``Unavailable``.
    - Peers: tickers of the same registry sector, sorted, at most ``max_peers``.
    - Breadth universe: the caller's tickers, or ``VN30_SEED`` (the VN30 block of the
      registry's static seed, Q1/2026). It is today's list, not a point-in-time membership,
      so breadth carries ``survivorship_bias``.

Time: every method takes ``as_of`` (default: today ICT, without today's bar while the session
is still trading) and only reads data dated on or before it.

Results: each method returns the ``src.stats`` report, or ``Unavailable`` with a Vietnamese
reason when data is missing. ``Unavailable`` is not cached, so a later sync can fill it.
CPU-heavy pandas work runs in ``asyncio.to_thread``. Results are cached in-process (TTL + LRU)
by (method, arguments, as_of date); the cache is per process (API and bot do not share it).

Owner: market segment.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, Protocol

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from src.market.baserate import MARKET_INDEXES, FundamentalPoint, FundamentalsProvider
from src.market.corporate_actions import CorporateActionRepository
from src.market.registry_types import Sector, SymbolInfo
from src.market.stats_inputs import frame_from_candles, pit_from_points
from src.platform.logging import get_logger
from src.stats.adjust import CorporateAction, cross_check
from src.stats.breadth import BreadthReport, analyze_breadth
from src.stats.common import Unavailable
from src.stats.conditions import Condition, ConditionError, EvalContext, condition_to_json
from src.stats.decisions import (
    BenchmarkComparison,
    ClosedTrade,
    DecisionReport,
    analyze_decisions,
    benchmark_same_cash_flows,
)
from src.stats.drawdown import DrawdownReport, analyze_drawdown
from src.stats.events import EventStudyReport, event_study
from src.stats.extremes import ExtremesReport, find_extremes
from src.stats.frame import PriceFrame
from src.stats.invalidation import InvalidationRule, InvalidationStatus, evaluate
from src.stats.liquidity import LiquidityReport, analyze_liquidity
from src.stats.momentum import ChaseOutcome, MomentumReport, analyze_momentum, chase_outcomes
from src.stats.pit import PitFundamentals
from src.stats.portfolio import (
    CRISIS_WINDOWS,
    BootstrapReport,
    ConcentrationReport,
    CorrelationReport,
    CrisisReplayReport,
    bootstrap_portfolio,
    correlation_matrix,
    crisis_replay,
    sector_concentration,
)
from src.stats.report import ConditionalReturns
from src.stats.returns import DEFAULT_HORIZONS, conditional_returns
from src.stats.seasonality import SeasonalityReport, analyze_seasonality
from src.stats.valuation import ValuationReport, analyze_valuation
from src.stats.volregime import VolRegimeReport, analyze_vol_regime, realized_vol

logger = get_logger(__name__)

MARKET_SYMBOL = "VNINDEX"
ETF_SYMBOL = "E1VFVN30"
# VN30 block of ``market.registry._STATIC_SEED`` (Q1/2026). Today's list, not point in time.
VN30_SEED: tuple[str, ...] = (
    "VCB", "VHM", "VIC", "FPT", "BID", "HPG", "GAS", "CTG", "TCB", "MBB",
    "MSN", "VRE", "SAB", "ACB", "VNM", "MWG", "PLX", "POW", "VPB", "STB",
    "SSI", "TPB", "GVR", "BCM", "PDR", "KDH", "BVH", "REE", "PNJ", "HDB",
)  # fmt: skip
VN30_LABEL = "VN30 (danh sách Q1/2026)"
CRISIS_HISTORY_START = min(w.start for w in CRISIS_WINDOWS) - timedelta(days=30)
DEFAULT_HISTORY_DAYS = 3650
DEFAULT_MAX_PEERS = 8
MAX_UNIVERSE = 200
EXTREME_WINDOW = 20
EXTREME_HIGH_WINDOW = 250
EventKind = Literal["earnings", "ex_date"]

# ── Ports ────────────────────────────────────────────────────────────────────


class CandleSource(Protocol):
    """``OHLCVService`` satisfies this: daily candles with date/open/high/low/close/volume."""

    async def get_candles(self, ticker: str, from_date: date, to_date: date) -> Sequence[Any]: ...


class SymbolLookup(Protocol):
    """``market.registry.registry`` satisfies this."""

    def get(self, ticker: str) -> SymbolInfo | None: ...

    def list_by_sector(self, sector: Sector) -> list[SymbolInfo]: ...


SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


# ── Aggregates returned by the multi-part methods ───────────────────────────


@dataclass(frozen=True)
class PortfolioStats:
    """Portfolio analyses; each part is a ``src.stats`` report or ``Unavailable``."""

    weights: dict[str, float]
    correlation: CorrelationReport | Unavailable
    concentration: ConcentrationReport | Unavailable
    bootstrap: BootstrapReport | Unavailable
    crisis: CrisisReplayReport | Unavailable


@dataclass(frozen=True)
class DecisionStats:
    """Decision log against VN-Index (``report.benchmark``) and the E1VFVN30 ETF."""

    report: DecisionReport
    etf: BenchmarkComparison | Unavailable


# ── Cache ────────────────────────────────────────────────────────────────────


class TTLCache:
    """Bounded in-process cache: entries expire after ``ttl`` seconds, LRU eviction.

    Used from the event loop only (not thread-safe). ``clock`` is injectable for tests.
    """

    def __init__(
        self, maxsize: int = 256, ttl: float = 900.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max = maxsize
        self._ttl = ttl
        self._clock = clock
        self._data: OrderedDict[Hashable, tuple[float, object]] = OrderedDict()

    def get(self, key: Hashable) -> object | None:
        hit = self._data.get(key)
        if hit is None:
            return None
        expires, value = hit
        if self._clock() >= expires:
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return value

    def put(self, key: Hashable, value: object) -> None:
        self._data[key] = (self._clock() + self._ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)


def _today_ict() -> date:
    from src.market.ohlcv_service import _today_ict as today  # noqa: PLC0415

    return today()


def _session_closed(ticker: str) -> bool:
    from src.market.baserate import _session_closed as closed  # noqa: PLC0415

    return closed(ticker)


# ── Service ──────────────────────────────────────────────────────────────────


class StatsService:
    """Application service over ``src.stats`` (one async method per analysis).

    Args:
        candles:         daily candle source (``OHLCVService``).
        session_factory: async session factory for ``market_corporate_actions``; None -> ex-date
                         events and adjustment cross-checks are unavailable.
        registry:        symbol lookup (sector, exchange); None -> no peers, no sectors.
        fundamentals:    P/E + EPS growth by publication date; None -> valuation unavailable.
        history_days:    calendar days of history per ticker for per-ticker analyses.
        max_peers:       cap on same-sector peers in ``valuation``.
        concurrency:     parallel candle / fundamentals fetches.
        today:           ICT date provider; ``session_closed(ticker)`` says whether today's
                         bar is final (both injectable for tests).
    """

    def __init__(
        self,
        candles: CandleSource,
        *,
        session_factory: SessionFactory | None = None,
        registry: SymbolLookup | None = None,
        fundamentals: FundamentalsProvider | None = None,
        history_days: int = DEFAULT_HISTORY_DAYS,
        max_peers: int = DEFAULT_MAX_PEERS,
        concurrency: int = 4,
        cache: TTLCache | None = None,
        today: Callable[[], date] = _today_ict,
        session_closed: Callable[[str], bool] = _session_closed,
    ) -> None:
        self._candles = candles
        self._sf = session_factory
        self._registry = registry
        self._fundamentals = fundamentals
        self._history_days = history_days
        self._max_peers = max_peers
        self._sem = asyncio.Semaphore(concurrency)
        self._cache = cache if cache is not None else TTLCache()
        self._today = today
        self._session_closed = session_closed

    # ── per-ticker analyses ─────────────────────────────────────────────────

    async def baserate(
        self,
        ticker: str,
        condition: Condition,
        horizons: Sequence[int] = DEFAULT_HORIZONS,
        *,
        as_of: date | None = None,
    ) -> ConditionalReturns | Unavailable:
        """Forward returns after ``condition`` held for ``ticker``, versus every day."""
        t, end = ticker.upper(), self._end(as_of)
        hs = tuple(sorted(set(horizons)))
        key = ("baserate", t, condition_to_json(condition), hs, end)

        async def compute() -> ConditionalReturns | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            pit = await self._pit(t)
            market = await self._market(end, frame.start, as_of=as_of)
            actions = await self._actions(t, end)
            warnings = [w.message for w in cross_check(frame, actions)] if actions else []
            try:
                return await asyncio.to_thread(
                    conditional_returns,
                    t,
                    condition,
                    frames={t: frame},
                    horizons=hs,
                    fundamentals={t: pit} if pit is not None else None,
                    market=market,
                    data_warnings=warnings,
                )
            except ConditionError:
                return Unavailable(
                    reason="Điều kiện cần dữ liệu chưa có (dữ liệu cơ bản hoặc VN-Index)."
                )

        return await self._cached(key, compute, "baserate", t)

    async def drawdown(
        self, ticker: str, *, as_of: date | None = None
    ) -> DrawdownReport | Unavailable:
        t, end = ticker.upper(), self._end(as_of)

        async def compute() -> DrawdownReport | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            return await asyncio.to_thread(analyze_drawdown, frame, as_of=end)

        return await self._cached(("drawdown", t, end), compute, "drawdown", t)

    async def vol_regime(
        self, ticker: str, *, as_of: date | None = None
    ) -> VolRegimeReport | Unavailable:
        t, end = ticker.upper(), self._end(as_of)

        async def compute() -> VolRegimeReport | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            try:
                return await asyncio.to_thread(analyze_vol_regime, frame, as_of=end)
            except ValueError:
                return Unavailable(
                    reason=f"Lịch sử giá của {t} chưa đủ dài (cần khoảng 270 phiên) để xếp mức "
                    "biến động."
                )

        return await self._cached(("vol_regime", t, end), compute, "vol_regime", t)

    async def momentum(
        self, ticker: str, *, as_of: date | None = None
    ) -> MomentumReport | Unavailable:
        t, end = ticker.upper(), self._end(as_of)

        async def compute() -> MomentumReport | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            return await asyncio.to_thread(analyze_momentum, frame, as_of=end)

        return await self._cached(("momentum", t, end), compute, "momentum", t)

    async def chases(
        self, ticker: str, buy_dates: Sequence[date], *, as_of: date | None = None
    ) -> list[ChaseOutcome]:
        """Outcomes of past buys made after a hot run-up; ``[]`` without prices."""
        t, end = ticker.upper(), self._end(as_of)
        dates = tuple(sorted(set(buy_dates)))

        async def compute() -> list[ChaseOutcome]:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return []
            return await asyncio.to_thread(chase_outcomes, frame, dates)

        return await self._cached(("chases", t, dates, end), compute, "chases", t)

    async def liquidity(
        self, ticker: str, position_value: float | None = None, *, as_of: date | None = None
    ) -> LiquidityReport | Unavailable:
        t, end = ticker.upper(), self._end(as_of)
        key = ("liquidity", t, position_value, end)

        async def compute() -> LiquidityReport | Unavailable:
            info = self._registry.get(t) if self._registry is not None else None
            if info is None:
                return Unavailable(reason=f"Chưa rõ sàn niêm yết của {t}.")
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            return await asyncio.to_thread(
                analyze_liquidity,
                frame,
                info.exchange.value,
                as_of=end,
                position_value=position_value,
            )

        return await self._cached(key, compute, "liquidity", t)

    async def event_study(
        self,
        ticker: str,
        kind: EventKind,
        *,
        as_of: date | None = None,
    ) -> EventStudyReport | Unavailable:
        """Returns after earnings (estimated publish dates) or ex-dates, market-adjusted."""
        t, end = ticker.upper(), self._end(as_of)
        if kind not in ("earnings", "ex_date"):
            raise ValueError(f"unknown event kind {kind!r}")

        async def compute() -> EventStudyReport | Unavailable:
            if kind == "earnings":
                points = await self._points(t)
                dates = sorted({p.published_on for p in points})
                label = "công bố KQKD (ngày ước tính)"
                empty = f"Chưa có ngày công bố KQKD của {t}."
            else:
                if self._sf is None:
                    return Unavailable(reason="Chưa nối bảng sự kiện doanh nghiệp.")
                dates = sorted({a.ex_date for a in await self._actions(t, end)})
                label = "GDKHQ"
                empty = f"Chưa có ngày GDKHQ nào của {t} trong dữ liệu."
            if not dates:
                return Unavailable(reason=empty)
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            market = await self._market(end, frame.start, as_of=as_of)
            return await asyncio.to_thread(
                event_study, frame, dates, market=market, as_of=end, event_label=label
            )

        return await self._cached(("event_study", t, kind, end), compute, "event_study", t)

    async def seasonality(
        self, ticker: str, *, as_of: date | None = None
    ) -> SeasonalityReport | Unavailable:
        t, end = ticker.upper(), self._end(as_of)

        async def compute() -> SeasonalityReport | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            return await asyncio.to_thread(analyze_seasonality, frame, as_of=end)

        return await self._cached(("seasonality", t, end), compute, "seasonality", t)

    async def valuation(
        self, ticker: str, *, as_of: date | None = None
    ) -> ValuationReport | Unavailable:
        """P/E (and P/B once a source exists) percentile versus own history and peers."""
        t, end = ticker.upper(), self._end(as_of)

        async def compute() -> ValuationReport | Unavailable:
            if self._fundamentals is None:
                return Unavailable(reason="Chưa nối nguồn dữ liệu cơ bản.")
            pit = await self._pit(t)
            peer_names = self.peers(t)
            peer_pits = await self._gather({p: self._pit(p) for p in peer_names})
            peers = {p: v for p, v in peer_pits.items() if v is not None}
            return await asyncio.to_thread(
                analyze_valuation, t, pit, end, peers=peers or None, estimated_publication=True
            )

        return await self._cached(("valuation", t, end), compute, "valuation", t)

    def peers(self, ticker: str) -> list[str]:
        """Same-sector tickers from the registry (not the ticker, not "Other"), capped."""
        if self._registry is None:
            return []
        t = ticker.upper()
        info = self._registry.get(t)
        if info is None or info.sector is Sector.OTHER:
            return []
        names = sorted(
            s.ticker.upper() for s in self._registry.list_by_sector(info.sector) if s.ticker
        )
        return [n for n in names if n != t][: self._max_peers]

    async def invalidation(
        self, rule: InvalidationRule, ticker: str, *, as_of: date | None = None
    ) -> InvalidationStatus | Unavailable:
        """Whether a quantitative invalidation rule holds on ``as_of``."""
        t, end = ticker.upper(), self._end(as_of)
        key = ("invalidation", t, rule.model_dump_json(), end)

        async def compute() -> InvalidationStatus | Unavailable:
            frame = await self._frame(t, end, as_of=as_of)
            if frame is None:
                return _no_prices(t)
            ctx = EvalContext(
                fundamentals=await self._pit(t), market=await self._market(end, as_of=as_of)
            )
            try:
                return await asyncio.to_thread(evaluate, rule, frame, ctx, end)
            except ConditionError:
                return Unavailable(
                    reason="Điều kiện cần dữ liệu chưa có (dữ liệu cơ bản hoặc VN-Index)."
                )

        return await self._cached(key, compute, "invalidation", t)

    # ── baskets ─────────────────────────────────────────────────────────────

    async def breadth(
        self,
        tickers: Sequence[str] | None = None,
        *,
        universe: str | None = None,
        as_of: date | None = None,
    ) -> BreadthReport | Unavailable:
        """Market breadth over ``tickers`` (default ``VN30_SEED``)."""
        names = _clean(tickers) if tickers else list(VN30_SEED)
        if len(names) > MAX_UNIVERSE:
            raise ValueError(f"at most {MAX_UNIVERSE} tickers per basket")
        label = universe or (VN30_LABEL if not tickers else "đang xét")
        end = self._end(as_of)
        key = ("breadth", tuple(names), label, end)

        async def compute() -> BreadthReport | Unavailable:
            frames = await self._frames(names, end, as_of=as_of)
            if not frames:
                return Unavailable(reason="Chưa có dữ liệu giá của rổ mã này.")
            return await asyncio.to_thread(analyze_breadth, frames, universe=label, as_of=end)

        return await self._cached(key, compute, "breadth", label)

    async def portfolio(
        self, holdings: Mapping[str, float], *, as_of: date | None = None
    ) -> PortfolioStats | Unavailable:
        """Correlation, sector concentration, bootstrap and crisis replay of ``holdings``
        (ticker -> market value). Holdings without history in a crisis window use VN-Index."""
        weights = {t.upper(): float(v) for t, v in holdings.items() if v and float(v) > 0}
        if not weights:
            return Unavailable(reason="Danh mục chưa có vị thế nào có giá trị.")
        end = self._end(as_of)
        key = ("portfolio", tuple(sorted(weights.items())), end)

        async def compute() -> PortfolioStats:
            frames = await self._frames(
                sorted(weights), end, start=CRISIS_HISTORY_START, as_of=as_of
            )
            market = await self._market(end, CRISIS_HISTORY_START, as_of=as_of)
            return await asyncio.to_thread(self._portfolio_sync, weights, frames, market, end)

        return await self._cached(key, compute, "portfolio", str(len(weights)))

    def _portfolio_sync(
        self,
        weights: dict[str, float],
        frames: dict[str, PriceFrame],
        market: PriceFrame | None,
        end: date,
    ) -> PortfolioStats:
        missing = [t for t in weights if t not in frames]
        priced = {t: frames[t] for t in weights if t in frames}
        correlation: CorrelationReport | Unavailable
        if len(priced) < 2:
            correlation = Unavailable(reason="Cần ít nhất 2 mã có dữ liệu giá để tính tương quan.")
        else:
            correlation = _or_unavailable(
                lambda: correlation_matrix(priced, as_of=end), "tương quan"
            )
        sectors: dict[str, str] = {}
        for t in weights:
            info = self._registry.get(t) if self._registry is not None else None
            if info is not None and info.sector is not Sector.OTHER:
                sectors[t] = info.sector.value
        concentration = sector_concentration(weights, sectors)
        bootstrap: BootstrapReport | Unavailable
        if missing:
            bootstrap = Unavailable(reason=f"Thiếu dữ liệu giá: {', '.join(missing)}.")
        else:
            bootstrap = _or_unavailable(
                lambda: bootstrap_portfolio(priced, weights, as_of=end), "mô phỏng bootstrap"
            )
        windows = [w for w in CRISIS_WINDOWS if w.end <= end]
        crisis: CrisisReplayReport | Unavailable
        if not windows:
            crisis = Unavailable(reason="Chưa có giai đoạn khủng hoảng nào trước ngày tính.")
        else:
            replay_frames = {t: f.until(end) for t, f in priced.items()}
            proxies: dict[str, str] = {}
            if market is not None:
                replay_frames[MARKET_SYMBOL] = market.until(end)
                proxies = {t: MARKET_SYMBOL for t in weights if t != MARKET_SYMBOL}
            crisis = crisis_replay(replay_frames, weights, proxies=proxies, windows=windows)
        return PortfolioStats(
            weights=weights,
            correlation=correlation,
            concentration=concentration,
            bootstrap=bootstrap,
            crisis=crisis,
        )

    async def decisions(
        self, trades: Sequence[ClosedTrade], *, as_of: date | None = None
    ) -> DecisionStats | Unavailable:
        """Closed trades versus the same cash flows into VN-Index and E1VFVN30."""
        end = self._end(as_of)
        kept = sorted((tr for tr in trades if tr.exit_date <= end), key=lambda tr: tr.entry_date)
        if not kept:
            return Unavailable(reason="Chưa có giao dịch nào đã đóng trước ngày tính.")
        key = ("decisions", tuple(tr.model_dump_json() for tr in kept), end)

        async def compute() -> DecisionStats:
            start = kept[0].entry_date - timedelta(days=10)
            got = await self._frames([MARKET_SYMBOL, ETF_SYMBOL], end, start=start, as_of=as_of)
            index, etf = got.get(MARKET_SYMBOL), got.get(ETF_SYMBOL)
            report = await asyncio.to_thread(analyze_decisions, kept, benchmark=index)
            etf_cmp: BenchmarkComparison | Unavailable = (
                benchmark_same_cash_flows(kept, etf, ETF_SYMBOL)
                if etf is not None
                else Unavailable(reason=f"Chưa có dữ liệu giá {ETF_SYMBOL}.")
            )
            return DecisionStats(report=report, etf=etf_cmp)

        return await self._cached(key, compute, "decisions", str(len(kept)))

    async def extremes(
        self, tickers: Sequence[str] | str, *, as_of: date | None = None
    ) -> ExtremesReport | Unavailable:
        """Metrics of ``tickers`` (and VN-Index) at <= P5 or >= P95 of their own history."""
        names = _clean([tickers] if isinstance(tickers, str) else tickers)
        if MARKET_SYMBOL not in names:
            names.append(MARKET_SYMBOL)
        if len(names) > MAX_UNIVERSE:
            raise ValueError(f"at most {MAX_UNIVERSE} tickers per call")
        end = self._end(as_of)

        async def compute() -> ExtremesReport | Unavailable:
            frames = await self._frames(names, end, as_of=as_of)
            if not frames:
                return Unavailable(reason="Chưa có dữ liệu giá của các mã này.")
            return await asyncio.to_thread(_extremes_sync, frames, end)

        return await self._cached(("extremes", tuple(names), end), compute, "extremes", "")

    # ── internals ───────────────────────────────────────────────────────────

    def _end(self, as_of: date | None) -> date:
        return as_of or self._today()

    async def _cached(
        self, key: tuple[object, ...], compute: Callable[[], Any], method: str, subject: str
    ) -> Any:
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        started = time.monotonic()
        result = await compute()
        available = not isinstance(result, Unavailable)
        if available:
            self._cache.put(key, result)
        logger.info(
            "market.stats.computed",
            method=method,
            subject=subject,
            available=available,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        return result

    async def _frame(
        self, ticker: str, end: date, *, start: date | None = None, as_of: date | None
    ) -> PriceFrame | None:
        """Candles of ``ticker`` in [start, end]; None when absent or the source fails."""
        first = start or end - timedelta(days=self._history_days)
        try:
            async with self._sem:
                candles = list(await self._candles.get_candles(ticker, first, end) or [])
        except Exception as exc:  # noqa: BLE001 — a missing source is reported as Unavailable
            logger.warning(
                "market.stats.candles_failed", ticker=ticker, error_type=type(exc).__name__
            )
            return None
        candles = [c for c in candles if c.date <= end]
        if (
            as_of is None
            and candles
            and candles[-1].date >= end
            and not self._session_closed(ticker)
        ):
            candles = candles[:-1]  # today's session is still trading: its bar is not final
        return frame_from_candles(ticker, candles)

    async def _frames(
        self,
        tickers: Sequence[str],
        end: date,
        *,
        start: date | None = None,
        as_of: date | None,
    ) -> dict[str, PriceFrame]:
        got = await self._gather(
            {t: self._frame(t, end, start=start, as_of=as_of) for t in tickers}
        )
        return {t: f for t, f in got.items() if f is not None}

    async def _market(
        self, end: date, start: date | None = None, *, as_of: date | None
    ) -> PriceFrame | None:
        """VN-Index over the same span (``start`` defaults to ``history_days`` back)."""
        return await self._frame(MARKET_SYMBOL, end, start=start, as_of=as_of)

    async def _points(self, ticker: str) -> list[FundamentalPoint]:
        if self._fundamentals is None or ticker in MARKET_INDEXES:
            return []
        try:
            async with self._sem:
                return list(await self._fundamentals.get_fundamentals(ticker))
        except Exception as exc:  # noqa: BLE001 — missing fundamentals never block price stats
            logger.warning(
                "market.stats.fundamentals_failed", ticker=ticker, error_type=type(exc).__name__
            )
            return []

    async def _pit(self, ticker: str) -> PitFundamentals | None:
        points = await self._points(ticker)
        return pit_from_points(points) if points else None

    async def _actions(self, ticker: str, end: date) -> list[CorporateAction]:
        if self._sf is None:
            return []
        async with self._sf() as session:
            return await CorporateActionRepository(session).list_for(ticker, end=end)

    @staticmethod
    async def _gather(coros: Mapping[str, Any]) -> dict[str, Any]:
        keys = list(coros)
        values = await asyncio.gather(*(coros[k] for k in keys))
        return dict(zip(keys, values, strict=True))


# ── helpers ──────────────────────────────────────────────────────────────────


def _clean(tickers: Sequence[str]) -> list[str]:
    seen: dict[str, None] = {}
    for t in tickers:
        if t and t.strip():
            seen.setdefault(t.strip().upper(), None)
    return list(seen)


def _no_prices(ticker: str) -> Unavailable:
    return Unavailable(reason=f"Chưa có dữ liệu giá của {ticker}.")


def _or_unavailable[T](fn: Callable[[], T], what: str) -> T | Unavailable:
    """Run a stats call; its ``ValueError`` (too little data) becomes ``Unavailable``."""
    try:
        return fn()
    except (ValueError, KeyError) as exc:
        logger.info("market.stats.not_enough_data", analysis=what, error_type=type(exc).__name__)
        return Unavailable(reason=f"Không đủ dữ liệu chung để tính {what}.")


def extreme_series(frame: PriceFrame) -> dict[str, pd.Series]:
    """The briefing metrics of one ticker, one value per session (no look-ahead)."""
    close, volume = frame.close, frame.volume
    t = frame.ticker
    high = close.rolling(EXTREME_HIGH_WINDOW, min_periods=1).max()
    avg_volume = volume.rolling(EXTREME_WINDOW).mean()
    return {
        f"{t}: lợi nhuận {EXTREME_WINDOW} phiên": close.pct_change(EXTREME_WINDOW),
        f"{t}: khoảng cách tới đỉnh {EXTREME_HIGH_WINDOW} phiên": close / high - 1.0,
        f"{t}: biến động {EXTREME_WINDOW} phiên (năm hoá)": realized_vol(close, EXTREME_WINDOW),
        f"{t}: khối lượng so với trung bình {EXTREME_WINDOW} phiên": (
            volume / avg_volume.where(avg_volume > 0)
        ),
    }


_PERCENT_PREFIXES = ("lợi nhuận", "khoảng cách", "biến động")


def _extremes_sync(frames: Mapping[str, PriceFrame], end: date) -> ExtremesReport:
    series: dict[str, pd.Series] = {}
    for frame in frames.values():
        series.update(extreme_series(frame))
    percent = [n for n in series if n.split(": ", 1)[1].startswith(_PERCENT_PREFIXES)]
    return find_extremes(series, as_of=end, percent=percent)


__all__ = [
    "ETF_SYMBOL",
    "MARKET_SYMBOL",
    "VN30_LABEL",
    "VN30_SEED",
    "CandleSource",
    "DecisionStats",
    "EventKind",
    "PortfolioStats",
    "StatsService",
    "SymbolLookup",
    "TTLCache",
    "extreme_series",
]
