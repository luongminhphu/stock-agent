"""D-33 / D-06 — open alerts are unique per (user, dedup_key); one reminder per item."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.platform.db import AsyncSessionLocal
from src.watchlist.models import (
    Alert,
    AlertConditionType,
    AlertStatus,
    Reminder,
    ReminderFrequency,
    WatchlistItem,
)
from src.watchlist.review_outcome_reactor import ReviewOutcomeReactor

pytestmark = pytest.mark.anyio


def _alert(item_id: int, status: AlertStatus, key: str = "k1") -> Alert:
    return Alert(
        user_id="u-dd",
        ticker="HPG",
        watchlist_item_id=item_id,
        condition_type=AlertConditionType.THESIS_TRIGGER,
        threshold=0.0,
        status=status,
        dedup_key=key,
    )


async def _item() -> int:
    async with AsyncSessionLocal() as s:
        item = WatchlistItem(user_id="u-dd", ticker="HPG", priority=1)
        s.add(item)
        await s.commit()
        return item.id


async def _count_alerts() -> int:
    async with AsyncSessionLocal() as s:
        return (await s.execute(select(func.count()).select_from(Alert))).scalar_one()


async def test_second_open_alert_with_same_key_is_rejected() -> None:
    item_id = await _item()
    async with AsyncSessionLocal() as s:
        s.add(_alert(item_id, AlertStatus.ACTIVE))
        await s.commit()
        s.add(_alert(item_id, AlertStatus.TRIGGERED))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_closed_alerts_do_not_block_a_new_open_one() -> None:
    item_id = await _item()
    async with AsyncSessionLocal() as s:
        s.add_all([_alert(item_id, AlertStatus.DISMISSED), _alert(item_id, AlertStatus.EXPIRED)])
        s.add(_alert(item_id, AlertStatus.ACTIVE))
        s.add(_alert(item_id, AlertStatus.ACTIVE, key="k2"))
        await s.commit()
    assert await _count_alerts() == 4


async def test_reactor_race_loser_skips_without_breaking_the_transaction() -> None:
    item_id = await _item()
    async with AsyncSessionLocal() as s:
        s.add(_alert(item_id, AlertStatus.ACTIVE))  # the concurrent winner
        await s.commit()

    async with AsyncSessionLocal() as s:
        item = await s.get(WatchlistItem, item_id)
        assert item is not None
        real_execute = s.execute
        calls = {"n": 0}

        async def _execute_missing_first(stmt, *a, **kw):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if calls["n"] == 1:  # the pre-insert existence check loses the race
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            return await real_execute(stmt, *a, **kw)

        s.execute = _execute_missing_first  # type: ignore[method-assign]
        item.note = "updated in the same transaction"
        await ReviewOutcomeReactor(session_factory=None)._ensure_alert(
            session=s,
            review=SimpleNamespace(id=1, confidence=0.8),
            thesis=SimpleNamespace(id=1, user_id="u-dd", ticker="HPG"),
            next_watch_items=["giá giữ trên MA50"],
            dedup_key="k1",
            item=item,
            verdict="BEARISH",
        )
        await s.commit()  # outer transaction still usable

    assert await _count_alerts() == 1
    async with AsyncSessionLocal() as s:
        item = await s.get(WatchlistItem, item_id)
        assert item is not None and item.note == "updated in the same transaction"


async def test_one_reminder_per_watchlist_item() -> None:
    item_id = await _item()
    async with AsyncSessionLocal() as s:
        s.add(
            Reminder(user_id="u-dd", watchlist_item_id=item_id, frequency=ReminderFrequency.DAILY)
        )
        await s.commit()
        s.add(
            Reminder(user_id="u-dd", watchlist_item_id=item_id, frequency=ReminderFrequency.DAILY)
        )
        with pytest.raises(IntegrityError):
            await s.commit()
