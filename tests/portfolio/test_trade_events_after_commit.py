"""A-02/S-04 — a trade's UserActionEvent and SELL replay only happen after the trade commits."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.platform.db import AsyncSessionLocal
from src.platform.event_bus import EventBus
from src.portfolio.trade_usecase import TradeUseCase

U = "u-a02-trade"


def _bus() -> EventBus:
    return EventBus()


@pytest.mark.anyio
async def test_buy_event_published_after_commit_only() -> None:
    bus = _bus()
    with patch("src.platform.event_bus.get_event_bus", return_value=bus):
        async with AsyncSessionLocal() as s:
            uc = TradeUseCase(session=s, quote_service=None)
            await uc.execute_buy(user_id=U, ticker="VNM", qty=100, price=60_000)
            assert bus._queue.qsize() == 0  # nothing before commit
            await s.commit()
    assert bus._queue.qsize() == 1


@pytest.mark.anyio
async def test_sell_rolled_back_publishes_nothing_and_skips_replay() -> None:
    bus = _bus()
    spawned: list[object] = []
    with (
        patch("src.platform.event_bus.get_event_bus", return_value=bus),
        patch("src.platform.event_bus._SPAWNED", new=set()) as tasks,
    ):
        async with AsyncSessionLocal() as s:
            uc = TradeUseCase(session=s, quote_service=None)
            await uc.execute_buy(user_id=U + "2", ticker="MWG", qty=100, price=50_000)
            await uc.execute_sell(user_id=U + "2", ticker="MWG", qty=100, price=52_000)
            await s.rollback()
        spawned.extend(tasks)
    assert bus._queue.qsize() == 0
    assert spawned == []
