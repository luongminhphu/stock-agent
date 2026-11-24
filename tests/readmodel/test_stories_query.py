"""readmodel.stories_query — precedents, BUY days in ICT, Unavailable inputs, chase order."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

from src.portfolio.models import Position, Trade, TradeType
from src.readmodel.stories_query import StoryLoader, buy_dates, precedents_from
from src.stats.common import Unavailable
from src.stats.momentum import ChaseOutcome

NA = Unavailable(reason="Chưa có dữ liệu.")


@dataclass
class Analog:
    entry_date: date
    returns: dict[int, float]
    max_drawdown: dict[int, float] = field(default_factory=dict)


@dataclass
class Report:
    analogs: list[Analog]


def report() -> Report:
    return Report(
        [
            Analog(date(2024, 3, 1), {60: 0.12}, {60: -0.05}),
            Analog(date(2023, 1, 5), {60: -0.08}, {60: -0.15}),
            Analog(date(2022, 6, 1), {20: 0.1}, {20: -0.02}),  # no 60-session outcome
        ]
    )


class FakeStats:
    """Every statistic Unavailable unless given; ``fail`` makes every call raise."""

    def __init__(self, *, fail: bool = False, drawdown: Any = NA, vol: Any = NA) -> None:
        self.fail, self.dd, self.vol = fail, drawdown, vol
        self.liquidity_calls: list[float] = []

    def _check(self) -> None:
        if self.fail:
            raise RuntimeError("provider said: secret-token-123")

    async def momentum(self, t: str) -> Any:
        self._check()
        return NA

    async def drawdown(self, t: str) -> Any:
        self._check()
        return self.dd

    async def valuation(self, t: str) -> Any:
        self._check()
        return NA

    async def vol_regime(self, t: str) -> Any:
        self._check()
        return self.vol

    async def liquidity(self, t: str, position_value: float) -> Any:
        self._check()
        self.liquidity_calls.append(position_value)
        return NA

    async def chases(self, t: str, dates: tuple[date, ...]) -> list[ChaseOutcome]:
        self._check()
        return [
            ChaseOutcome(ticker=t, buy_date=d, ret=0.01, sessions=60, complete=True) for d in dates
        ]


class SlowStats(FakeStats):
    """Valuation hangs (a slow fundamentals source): the stories step must time out."""

    async def valuation(self, t: str) -> Any:
        await asyncio.sleep(5)
        return NA


def test_precedents_from_analogs() -> None:
    ps = precedents_from(report())
    assert [(p.entry_date, p.ret, p.max_drawdown) for p in ps] == [
        (date(2024, 3, 1), 0.12, -0.05),
        (date(2023, 1, 5), -0.08, -0.15),
    ]
    assert precedents_from(None) == []


async def test_buy_dates_ict_and_buy_only(session: Any) -> None:
    pos = Position(user_id="u", ticker="fpt", qty=100, avg_cost=100.0)
    session.add(pos)
    await session.flush()

    def trade(kind: TradeType, at: datetime, user: str = "u") -> Trade:
        return Trade(
            user_id=user, ticker="fpt", position_id=pos.id, trade_type=kind,
            qty=100, price=100.0, traded_at=at,
        )  # fmt: skip

    session.add_all(
        [
            trade(TradeType.BUY, datetime(2025, 3, 3, 18, 0, tzinfo=UTC)),  # 01:00 ICT on 04/03
            trade(TradeType.SELL, datetime(2025, 4, 1, 3, 0, tzinfo=UTC)),
            trade(TradeType.BUY, datetime(2025, 5, 1, 3, 0, tzinfo=UTC), user="other"),
        ]
    )
    await session.flush()
    assert await buy_dates(session, "u") == {"FPT": (date(2025, 3, 4),)}


async def test_no_trades_no_chases() -> None:
    assert await StoryLoader(FakeStats()).user_chases({}) == []


async def test_user_chases_newest_first_across_tickers() -> None:
    out = await StoryLoader(FakeStats()).user_chases(
        {"FPT": (date(2025, 1, 2), date(2025, 6, 2)), "HPG": (date(2025, 3, 2),)}
    )
    assert [(c.ticker, c.buy_date) for c in out] == [
        ("FPT", date(2025, 6, 2)),
        ("HPG", date(2025, 3, 2)),
        ("FPT", date(2025, 1, 2)),
    ]


async def test_unavailable_inputs_become_none() -> None:
    loader = StoryLoader(FakeStats())
    kw: dict[str, Any] = dict(
        held=True, pnl=0.02, typical_drawdown=-0.08, position_value=None, chases=[]
    )
    assert [s["kind"] for s in await loader.stories("FPT", None, **kw)] == ["no_history"]
    calm = await loader.stories("FPT", report(), **kw)
    assert [s["kind"] for s in calm] == ["calm"]
    assert "FPT" in calm[0]["headline"]


async def test_stories_use_stats_and_liquidity_only_with_position_value() -> None:
    stats = FakeStats(
        drawdown=SimpleNamespace(current_drawdown=-0.3, current_percentile=0.05),
        vol=SimpleNamespace(regime="cao"),
    )
    loader = StoryLoader(stats)
    out = await loader.stories(
        "VNINDEX", report(), held=False, pnl=None, typical_drawdown=None,
        position_value=None, chases=[], subject="VN-Index",
    )  # fmt: skip
    assert [s["kind"] for s in out] == ["deep_drop", "wild"]
    assert out[0]["headline"].startswith("VN-Index")
    assert out[0]["evidence"]["n"] == 2 and out[0]["evidence"]["wins"] == 1
    assert stats.liquidity_calls == []
    await loader.stories(
        "FPT", report(), held=True, pnl=0.0, typical_drawdown=None,
        position_value=1e9, chases=[],
    )  # fmt: skip
    assert stats.liquidity_calls == [1e9]
