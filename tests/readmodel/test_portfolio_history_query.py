"""A-05: PortfolioHistoryQuery.timeline merges trades and direct edits (readmodel)."""

from __future__ import annotations

import pytest

from src.portfolio.service import PortfolioService
from src.readmodel.portfolio_history_query import PortfolioHistoryQuery


@pytest.mark.asyncio
async def test_timeline_merges_trades_and_edits_newest_first(session):
    svc = PortfolioService(session)
    await svc.buy("u1", "FPT", qty=1_000.0, price=80_000.0)
    await svc.sell("u1", "FPT", qty=200.0, price=90_000.0)
    await svc.edit_position(user_id="u1", ticker="FPT", qty=900.0, avg_cost=75_000.0)
    await svc.buy("u1", "HPG", qty=100.0, price=25_000.0)

    items = await PortfolioHistoryQuery(session).timeline("u1", ticker="fpt", limit=50)

    assert [i.trade_type for i in items][:1] == ["edit"]
    assert sorted(i.trade_type for i in items) == ["buy", "edit", "sell"]
    assert {i.ticker for i in items} == {"FPT"}
    edit = items[0]
    assert edit.qty == 900.0
    assert edit.price == 75_000.0
    assert edit.realized_pnl is None
    assert edit.note is not None and edit.note.startswith("Sửa trực tiếp: 800 → 900 cp")
    stamps = [i.traded_at for i in items]
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.asyncio
async def test_timeline_truncates_to_limit_after_merge(session):
    svc = PortfolioService(session)
    await svc.buy("u1", "FPT", qty=1_000.0, price=80_000.0)
    await svc.buy("u1", "FPT", qty=1_000.0, price=82_000.0)
    await svc.edit_position(user_id="u1", ticker="FPT", qty=1_500.0)

    items = await PortfolioHistoryQuery(session).timeline("u1", limit=2)

    assert len(items) == 2
    assert items[0].trade_type == "edit"


@pytest.mark.asyncio
async def test_timeline_empty_for_unknown_user(session):
    assert await PortfolioHistoryQuery(session).timeline("nobody") == []
