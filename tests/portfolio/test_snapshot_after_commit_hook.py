"""A-04: the post-trade snapshot refresh lives in portfolio, not in the api adapter.

Covers ``TradeUseCase.after_commit`` (the post-commit hook every adapter calls) and
``PortfolioService.adjust_for_stock_event`` (before/after values for the adjust route,
which used to read ``svc._repo`` itself).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.portfolio.service import PortfolioService, PositionNotFoundError
from src.portfolio.trade_usecase import TradeResult, TradeUseCase


def _result(**overrides: object) -> TradeResult:
    base: dict[str, object] = dict(
        trade_id=1,
        position_id=2,
        ticker="FPT",
        trade_type="sell",
        qty=100.0,
        price=90_000.0,
        avg_cost=80_000.0,
        position_qty=0.0,
        realized_pnl=1_000_000.0,
        position_closed=True,
    )
    base.update(overrides)
    return TradeResult(**base)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_after_commit_refreshes_snapshot_with_position_closed():
    quote = object()
    uc = TradeUseCase(session=AsyncMock(), quote_service=quote)
    refresh = AsyncMock()
    with patch("src.portfolio.eod_snapshot_service.refresh_snapshot_after_commit", refresh):
        await uc.after_commit("u1", _result())

    refresh.assert_awaited_once_with(quote, "u1", "FPT", position_closed=True)


@pytest.mark.asyncio
async def test_after_commit_never_raises_when_refresh_breaks():
    uc = TradeUseCase(session=AsyncMock(), quote_service=object())
    with patch(
        "src.portfolio.eod_snapshot_service.AsyncSessionLocal",
        side_effect=RuntimeError("db down"),
    ):
        await uc.after_commit("u1", _result(position_closed=False))


@pytest.mark.asyncio
async def test_adjust_for_stock_event_returns_before_values(session):
    svc = PortfolioService(session)
    bought, _ = await svc.buy("u1", "HPG", qty=1_000.0, price=25_000.0)
    avg_before = bought.avg_cost  # includes fees

    outcome = await svc.adjust_for_stock_event("u1", "hpg", ratio=0.15, reason="stock_dividend")

    assert outcome.old_qty == 1_000.0
    assert outcome.old_avg_cost == avg_before
    assert outcome.position.avg_cost == pytest.approx(avg_before / 1.15)
    assert outcome.position.qty == pytest.approx(1_150.0)
    assert outcome.bonus_qty == pytest.approx(150.0)
    assert outcome.trade.ticker == "HPG"


@pytest.mark.asyncio
async def test_adjust_for_stock_event_without_position_raises(session):
    with pytest.raises(PositionNotFoundError):
        await PortfolioService(session).adjust_for_stock_event("u1", "HPG", ratio=0.15)
