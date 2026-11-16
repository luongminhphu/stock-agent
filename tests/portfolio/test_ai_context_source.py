"""PortfolioAIContextSource — portfolio read-side injected into the ai segment."""

from __future__ import annotations

import datetime

from src.portfolio.ai_context import PortfolioAIContextSource, PositionExposure
from src.portfolio.models import Position

USER = "u-ai-ctx"


async def test_open_position_exposures_only_open_rows(session) -> None:
    session.add_all(
        [
            Position(user_id=USER, ticker="VCB", sector="Banking", qty=100, avg_cost=90_000),
            Position(user_id=USER, ticker="HPG", sector=None, qty=200, avg_cost=28_000),
            Position(
                user_id=USER,
                ticker="FPT",
                sector="Tech",
                qty=0,
                avg_cost=100_000,
                closed_at=datetime.datetime.now(datetime.UTC),
            ),
            Position(user_id="other", ticker="VNM", sector="Food", qty=10, avg_cost=70_000),
        ]
    )
    await session.flush()

    rows = await PortfolioAIContextSource().open_position_exposures(session, USER)

    assert sorted(rows, key=lambda r: r.sector or "") == [
        PositionExposure(sector=None, qty=200, avg_cost=28_000),
        PositionExposure(sector="Banking", qty=100, avg_cost=90_000),
    ]


async def test_portfolio_context_empty_user(session) -> None:
    ctx = await PortfolioAIContextSource().portfolio_context(session, USER)
    assert ctx.has_positions is False
