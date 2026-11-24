"""StatsService: loads data through fake sources (no network) and calls src.stats."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.market.baserate import FundamentalPoint
from src.market.corporate_actions import CorporateActionRepository
from src.market.ohlcv_service import Candle
from src.market.registry_types import Exchange, Sector, SymbolInfo
from src.market.stats_inputs import frame_from_candles
from src.market.stats_service import (
    ETF_SYMBOL,
    MARKET_SYMBOL,
    VN30_LABEL,
    VN30_SEED,
    DecisionStats,
    PortfolioStats,
    StatsService,
    TTLCache,
)
from src.stats import MarketRegime, PriceVsMA
from src.stats.adjust import CorporateAction, CorporateActionKind
from src.stats.breadth import BreadthReport
from src.stats.common import Unavailable
from src.stats.decisions import ClosedTrade, DecisionReport
from src.stats.drawdown import DrawdownReport, analyze_drawdown
from src.stats.events import EventStudyReport
from src.stats.extremes import ExtremesReport
from src.stats.frame import PriceFrame
from src.stats.invalidation import InvalidationRule, InvalidationStatus
from src.stats.liquidity import LiquidityReport
from src.stats.portfolio import CrisisOutcome, CrisisReplayReport
from src.stats.report import ConditionalReturns
from src.stats.seasonality import SeasonalityReport
from src.stats.valuation import FieldValuation, ValuationReport
from src.stats.volregime import VolRegimeReport
from tests.stats.factories import assert_plain_summary, random_frame

TODAY = date(2026, 6, 30)


def _frame(ticker: str, start: str, seed: int, end: date = TODAY) -> PriceFrame:
    n = len(pd.bdate_range(start, end))
    return random_frame(n, seed=seed, ticker=ticker, start=start)


def _candles(frame: PriceFrame) -> list[Candle]:
    return [
        Candle(
            ticker=frame.ticker,
            date=ts.date(),
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=int(r.volume),
            value=0.0,
        )
        for ts, r in frame.data.iterrows()
    ]


class FakeCandles:
    def __init__(self, frames: dict[str, PriceFrame], fail: set[str] | None = None) -> None:
        self.bars = {t: _candles(f) for t, f in frames.items()}
        self.fail = fail or set()
        self.calls: list[tuple[str, date, date]] = []

    async def get_candles(self, ticker: str, from_date: date, to_date: date) -> list[Candle]:
        self.calls.append((ticker, from_date, to_date))
        if ticker in self.fail:
            raise RuntimeError("source down: secret-token")
        return [c for c in self.bars.get(ticker, []) if from_date <= c.date <= to_date]


class FakeRegistry:
    def __init__(self, infos: list[SymbolInfo]) -> None:
        self._by = {i.ticker: i for i in infos}

    def get(self, ticker: str) -> SymbolInfo | None:
        return self._by.get(ticker.upper())

    def list_by_sector(self, sector: Sector) -> list[SymbolInfo]:
        return [i for i in self._by.values() if i.sector == sector]


class FakeFundamentals:
    def __init__(self, points: dict[str, list[FundamentalPoint]]) -> None:
        self.points = points
        self.calls: list[str] = []

    async def get_fundamentals(self, ticker: str) -> list[FundamentalPoint]:
        self.calls.append(ticker)
        return self.points.get(ticker, [])


def _quarterly(seed: int, start: date = date(2016, 3, 31), end: date = TODAY) -> list:
    rng = np.random.default_rng(seed)
    ends = pd.date_range(start, end, freq="QE")
    return [
        FundamentalPoint(
            published_on=(e + pd.Timedelta(days=45)).date(),
            pe=float(rng.uniform(6, 25)),
            eps_growth_yoy=float(rng.uniform(-0.3, 0.5)),
        )
        for e in ends
        if (e + pd.Timedelta(days=45)).date() <= end
    ]


def _info(t: str, sector: Sector, exchange: Exchange = Exchange.HOSE) -> SymbolInfo:
    return SymbolInfo(t, t, exchange, sector)


REGISTRY = FakeRegistry(
    [
        _info("AAA", Sector.TECHNOLOGY),
        _info("BBB", Sector.BANKING),
        _info("CCC", Sector.TECHNOLOGY),
        _info("DDD", Sector.TECHNOLOGY),
        _info("EEE", Sector.OTHER),
    ]
)


def _frames() -> dict[str, PriceFrame]:
    return {
        "AAA": _frame("AAA", "2015-01-05", 1),
        "BBB": _frame("BBB", "2012-01-03", 2),
        "CCC": _frame("CCC", "2019-01-02", 3),
        MARKET_SYMBOL: _frame(MARKET_SYMBOL, "2006-01-02", 4),
        ETF_SYMBOL: _frame(ETF_SYMBOL, "2016-01-04", 5),
    }


def _service(
    frames: dict[str, PriceFrame] | None = None, **kw: object
) -> tuple[StatsService, FakeCandles]:
    source = FakeCandles(frames if frames is not None else _frames())
    defaults: dict[str, object] = {
        "registry": REGISTRY,
        "fundamentals": FakeFundamentals(
            {"AAA": _quarterly(1), "CCC": _quarterly(3), "DDD": _quarterly(4)}
        ),
        "today": lambda: TODAY,
        "session_closed": lambda _t: True,
    }
    defaults.update(kw)
    return StatsService(source, **defaults), source  # type: ignore[arg-type]


def _summaries(*reports: object) -> None:
    for r in reports:
        assert not isinstance(r, Unavailable), r
        assert_plain_summary(r.plain_summary())  # type: ignore[attr-defined]


# ── happy paths: every method, every summary through stats.language ─────────


async def test_every_analysis_returns_a_report_with_a_plain_summary(engine):
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as session:
        await CorporateActionRepository(session).add_if_absent(
            "AAA",
            [
                CorporateAction(
                    ex_date=date(2016 + i, 6, 15),
                    kind=CorporateActionKind.CASH_DIVIDEND,
                    cash_per_share=10.0,
                )
                for i in range(8)
            ],
            source="manual",
        )
        await session.commit()
    svc, _ = _service(session_factory=sf)

    base = await svc.baserate("AAA", PriceVsMA(window=50, side="above"), (5, 20))
    assert isinstance(base, ConditionalReturns) and [h.horizon for h in base.horizons] == [5, 20]
    dd = await svc.drawdown("AAA")
    vol = await svc.vol_regime("AAA")
    liq = await svc.liquidity("AAA", position_value=2e9)
    earn = await svc.event_study("AAA", "earnings")
    exd = await svc.event_study("AAA", "ex_date")
    seas = await svc.seasonality("AAA")
    val = await svc.valuation("AAA")
    br = await svc.breadth(["AAA", "BBB", "CCC"])
    ext = await svc.extremes(["AAA", "BBB"])
    inv = await svc.invalidation(
        InvalidationRule(label="Dưới MA200", condition=PriceVsMA(window=200, side="below")), "AAA"
    )
    assert isinstance(dd, DrawdownReport) and isinstance(vol, VolRegimeReport)
    assert isinstance(liq, LiquidityReport) and liq.exchange == "HOSE"
    assert isinstance(earn, EventStudyReport) and earn.n_events_input == len(_quarterly(1))
    assert isinstance(exd, EventStudyReport) and exd.n_events_input == 8
    assert isinstance(seas, SeasonalityReport) and isinstance(val, ValuationReport)
    assert isinstance(br, BreadthReport) and br.survivorship_bias
    assert isinstance(ext, ExtremesReport) and isinstance(inv, InvalidationStatus)
    _summaries(base, dd, vol, liq, earn, exd, seas, val, br, ext, inv)

    pe = val.fields["pe"]
    assert isinstance(pe, FieldValuation) and pe.peers.available  # CCC, DDD
    assert isinstance(val.fields["pb"], Unavailable)  # no P/B source yet: said, not invented

    pf = await svc.portfolio({"AAA": 60e6, "BBB": 40e6})
    assert isinstance(pf, PortfolioStats)
    _summaries(pf.correlation, pf.concentration, pf.bootstrap, pf.crisis)
    assert pf.concentration.sector_shares == {"Technology": 0.6, "Banking": 0.4}  # type: ignore[union-attr]

    trades = [
        ClosedTrade(
            ticker="AAA",
            entry_date=date(2023, 1, 5),
            exit_date=date(2023, 6, 5),
            entry_price=20_000,
            exit_price=22_000,
            qty=1000,
        ),
        ClosedTrade(
            ticker="BBB",
            entry_date=date(2024, 2, 1),
            exit_date=date(2024, 9, 3),
            entry_price=30_000,
            exit_price=27_000,
            qty=500,
        ),
    ]
    dec = await svc.decisions(trades)
    assert isinstance(dec, DecisionStats) and isinstance(dec.report, DecisionReport)
    _summaries(dec.report)
    assert dec.report.benchmark.available and dec.etf.available


async def test_crisis_replay_uses_vnindex_for_missing_history_back_to_2007():
    svc, source = _service()
    pf = await svc.portfolio({"AAA": 1, "CCC": 1})
    assert isinstance(pf, PortfolioStats) and isinstance(pf.crisis, CrisisReplayReport)
    by_key = {r.window.key: r.outcome for r in pf.crisis.results}
    # AAA lists in 2015, CCC in 2019: earlier windows are replayed with VN-Index.
    assert isinstance(by_key["2008"], CrisisOutcome)
    assert by_key["2008"].proxied == {"AAA": MARKET_SYMBOL, "CCC": MARKET_SYMBOL}
    assert by_key["2018"].proxied == {"CCC": MARKET_SYMBOL}  # type: ignore[union-attr]
    assert by_key["2022"].proxied == {}  # type: ignore[union-attr]
    starts = {t: a for t, a, _ in source.calls}
    assert starts[MARKET_SYMBOL] < date(2007, 10, 3)


async def test_crisis_window_without_any_history_is_unavailable():
    frames = _frames()
    frames[MARKET_SYMBOL] = _frame(MARKET_SYMBOL, "2015-01-05", 4)  # index history too short
    svc, _ = _service(frames)
    pf = await svc.portfolio({"AAA": 1})
    assert isinstance(pf, PortfolioStats) and isinstance(pf.crisis, CrisisReplayReport)
    by_key = {r.window.key: r.outcome for r in pf.crisis.results}
    assert isinstance(by_key["2008"], Unavailable) and isinstance(by_key["2011"], Unavailable)
    assert isinstance(by_key["2020"], CrisisOutcome)
    assert_plain_summary(pf.crisis.plain_summary())


async def test_breadth_defaults_to_the_vn30_seed_list():
    frames = {t: _frame(t, "2020-01-02", i) for i, t in enumerate(VN30_SEED[:5])}
    svc, source = _service(frames)
    br = await svc.breadth()
    assert isinstance(br, BreadthReport)
    assert br.universe == VN30_LABEL and br.tickers == sorted(VN30_SEED[:5])
    assert {t for t, _, _ in source.calls} == set(VN30_SEED)
    assert len(VN30_SEED) == 30


def test_peers_same_sector_sorted_capped_without_self_or_other():
    svc, _ = _service(max_peers=1)
    assert svc.peers("aaa") == ["CCC"]
    svc, _ = _service()
    assert svc.peers("AAA") == ["CCC", "DDD"]
    assert svc.peers("EEE") == [] and svc.peers("ZZZ") == []


# ── look-ahead: as_of passes through to the data and the analysis ────────────


async def test_as_of_truncates_prices_and_matches_the_pure_function():
    cut = date(2024, 3, 29)
    frames = _frames()
    changed = dict(frames)
    later = frames["AAA"].data.copy()
    later.loc[later.index > pd.Timestamp(cut), ["open", "high", "low", "close"]] *= 0.3
    changed["AAA"] = frames["AAA"].with_data(later)
    a, source = _service(frames)
    b, _ = _service(changed)

    dd_a = await a.drawdown("AAA", as_of=cut)
    dd_b = await b.drawdown("AAA", as_of=cut)
    assert dd_a == dd_b and isinstance(dd_a, DrawdownReport)
    assert dd_a.period.end <= cut
    assert all(to <= cut for _, _, to in source.calls)
    loaded = frame_from_candles("AAA", [c for c in _candles(frames["AAA"]) if c.date <= cut])
    assert loaded is not None
    start = cut - timedelta(days=3650)
    assert dd_a == analyze_drawdown(loaded.until(cut).with_data(loaded.data.loc[str(start) :]))

    cond = PriceVsMA(window=20, side="above")
    assert await a.baserate("AAA", cond, as_of=cut) == await b.baserate("AAA", cond, as_of=cut)
    assert await a.event_study("AAA", "earnings", as_of=cut) == await b.event_study(
        "AAA", "earnings", as_of=cut
    )
    assert await a.extremes("AAA", as_of=cut) == await b.extremes("AAA", as_of=cut)


async def test_as_of_hides_fundamentals_published_later():
    cut = date(2022, 1, 1)
    early = FakeFundamentals({"AAA": _quarterly(1, end=cut)})
    full = FakeFundamentals({"AAA": _quarterly(1)})
    a, _ = _service(fundamentals=early, registry=None)
    b, _ = _service(fundamentals=full, registry=None)
    va, vb = await a.valuation("AAA", as_of=cut), await b.valuation("AAA", as_of=cut)
    assert va == vb
    ev = await b.event_study("AAA", "earnings", as_of=cut)
    assert isinstance(ev, EventStudyReport) and ev.n_ignored_after_as_of > 0


async def test_todays_bar_is_dropped_while_the_session_is_open():
    svc, _ = _service(session_closed=lambda _t: False)
    dd = await svc.drawdown("AAA")
    assert isinstance(dd, DrawdownReport) and dd.period.end < TODAY
    svc, _ = _service()
    dd = await svc.drawdown("AAA")
    assert isinstance(dd, DrawdownReport) and dd.period.end == TODAY
    # An explicit as_of is a closed day: its bar is kept.
    svc, _ = _service(session_closed=lambda _t: False)
    dd = await svc.drawdown("AAA", as_of=TODAY)
    assert isinstance(dd, DrawdownReport) and dd.period.end == TODAY


# ── cache ────────────────────────────────────────────────────────────────────


async def test_cache_by_method_args_and_as_of_with_ttl():
    now = [0.0]
    svc, source = _service(cache=TTLCache(maxsize=8, ttl=60.0, clock=lambda: now[0]))
    first = await svc.drawdown("AAA")
    n = len(source.calls)
    assert await svc.drawdown("aaa") is first and len(source.calls) == n
    await svc.drawdown("AAA", as_of=date(2025, 1, 2))  # other as_of: other key
    assert len(source.calls) == n + 1
    await svc.seasonality("AAA")  # other method: other key
    assert len(source.calls) == n + 2
    now[0] = 61.0
    again = await svc.drawdown("AAA")
    assert again == first and again is not first and len(source.calls) == n + 3


def test_ttl_cache_evicts_least_recently_used():
    cache = TTLCache(maxsize=2, ttl=100.0, clock=lambda: 0.0)
    cache.put(("a",), 1)
    cache.put(("b",), 2)
    assert cache.get(("a",)) == 1
    cache.put(("c",), 3)
    assert cache.get(("b",)) is None and cache.get(("a",)) == 1 and len(cache) == 2


async def test_unavailable_is_not_cached():
    frames = _frames()
    del frames["AAA"]
    svc, source = _service(frames)
    first = await svc.drawdown("AAA")
    assert isinstance(first, Unavailable) and "AAA" in first.reason
    source.bars["AAA"] = _candles(_frame("AAA", "2015-01-05", 1))
    assert isinstance(await svc.drawdown("AAA"), DrawdownReport)


# ── Unavailable paths ────────────────────────────────────────────────────────


async def test_missing_data_is_reported_as_unavailable():
    frames = _frames()
    frames["SHORT"] = _frame("SHORT", "2026-01-02", 9)
    del frames[ETF_SYMBOL]
    svc, _ = _service(frames, fundamentals=None)

    assert isinstance(await svc.valuation("AAA"), Unavailable)
    assert isinstance(await svc.event_study("AAA", "earnings"), Unavailable)
    assert isinstance(await svc.event_study("AAA", "ex_date"), Unavailable)  # no table wired
    assert isinstance(await svc.liquidity("ZZZ"), Unavailable)  # exchange unknown
    vol = await svc.vol_regime("SHORT")
    assert isinstance(vol, Unavailable) and "270" in vol.reason
    assert isinstance(await svc.portfolio({"AAA": 0}), Unavailable)
    assert isinstance(await svc.decisions([]), Unavailable)
    assert isinstance(await svc.breadth(["ZZZ"]), Unavailable)

    single = await svc.portfolio({"AAA": 1, "ZZZ": 1})
    assert isinstance(single, PortfolioStats)
    assert isinstance(single.correlation, Unavailable)
    assert isinstance(single.bootstrap, Unavailable) and "ZZZ" in single.bootstrap.reason

    trade = ClosedTrade(
        ticker="AAA",
        entry_date=date(2023, 1, 5),
        exit_date=date(2023, 6, 5),
        entry_price=10,
        exit_price=11,
        qty=1,
    )
    dec = await svc.decisions([trade])
    assert isinstance(dec, DecisionStats) and isinstance(dec.etf, Unavailable)
    later = await svc.decisions([trade], as_of=date(2023, 6, 1))  # exits after as_of: skipped
    assert isinstance(later, Unavailable)


async def test_condition_needing_missing_data_is_unavailable():
    frames = _frames()
    del frames[MARKET_SYMBOL]
    svc, _ = _service(frames)
    cond = MarketRegime(regime="above_ma")
    assert isinstance(await svc.baserate("AAA", cond), Unavailable)
    rule = InvalidationRule(label="Thị trường xấu", condition=cond)
    assert isinstance(await svc.invalidation(rule, "AAA"), Unavailable)


async def test_source_errors_become_unavailable_without_exception_text():
    svc, _ = _service()
    svc._candles.fail.add("AAA")  # type: ignore[attr-defined]
    out = await svc.drawdown("AAA")
    assert isinstance(out, Unavailable) and "secret" not in out.reason


async def test_unknown_event_kind_is_rejected():
    svc, _ = _service()
    with pytest.raises(ValueError):
        await svc.event_study("AAA", "split")  # type: ignore[arg-type]


async def test_momentum_cached_per_day():
    svc, source = _service()
    first = await svc.momentum("AAA")
    n = len(source.calls)
    assert not isinstance(first, Unavailable)
    assert await svc.momentum("aaa") is first and len(source.calls) == n


async def test_chases_cached_and_empty_without_prices():
    svc, source = _service()
    d = [TODAY - timedelta(days=400), TODAY - timedelta(days=200)]
    first = await svc.chases("AAA", d)
    n = len(source.calls)
    assert await svc.chases("AAA", d[::-1] + d) is first and len(source.calls) == n
    empty, _ = _service({})
    assert await empty.chases("ZZZ", d) == []
