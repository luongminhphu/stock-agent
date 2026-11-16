"""D-28: readmodel cache is evicted after commit (never before), and on trade/thesis events."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.platform.events import ThesisClosedEvent, UserActionEvent
from src.readmodel import attention_service, cache_subscriber
from src.readmodel.cache_subscriber import (
    get_cache,
    invalidate_after_commit,
    invalidate_user_views,
)

U = "cache-user"


def _fill() -> None:
    c = get_cache()
    c.set("thesis_detail", U, {"t": 1}, extra="1")
    c.set("thesis_detail", U, {"t": 2}, extra="2")
    c.set("stats", U, {"s": 1})
    c.set("recent_signals", U, [1], extra="7")
    c.set("scan_latest", U, {"scan": 1})
    attention_service._cache.set("attention", U, {"a": 1}, extra="20")


def _alive(ns: str, extra: str = "") -> bool:
    cache = attention_service._cache if ns == "attention" else get_cache()
    return cache.get(ns, U, extra=extra) is not None


@pytest.fixture(autouse=True)
def _clean():  # type: ignore[no-untyped-def]
    get_cache().invalidate_user(U)
    attention_service._cache.invalidate_user(U)
    yield
    get_cache().invalidate_user(U)
    attention_service._cache.invalidate_user(U)


def test_invalidate_user_views_narrows_thesis_detail() -> None:
    _fill()
    invalidate_user_views(U, thesis_id=1)
    assert not _alive("thesis_detail", "1") and _alive("thesis_detail", "2")
    assert not _alive("stats") and not _alive("recent_signals", "7")
    assert not _alive("attention", "20")
    assert _alive("scan_latest"), "scan cache is not a thesis view"


def test_invalidate_user_views_none_evicts_everything() -> None:
    _fill()
    invalidate_user_views(U, None)
    assert not _alive("scan_latest") and not _alive("attention", "20")


@pytest.mark.asyncio
async def test_evicted_only_after_commit(engine) -> None:  # type: ignore[no-untyped-def]
    _fill()
    async with async_sessionmaker(engine)() as session:
        invalidate_after_commit(session, U, thesis_id=1)
        assert _alive("thesis_detail", "1"), "must not evict before commit"
        await session.commit()
    assert not _alive("thesis_detail", "1") and not _alive("stats")


@pytest.mark.asyncio
async def test_rollback_keeps_cache(engine) -> None:  # type: ignore[no-untyped-def]
    _fill()
    async with async_sessionmaker(engine)() as session:
        await session.execute(text("SELECT 1"))  # a write path always has an open transaction
        invalidate_after_commit(session, U)
        await session.rollback()
        await session.commit()  # a later commit must not replay the dropped eviction
    assert _alive("stats") and _alive("thesis_detail", "1")


def test_session_double_without_info_evicts_immediately() -> None:
    _fill()
    invalidate_after_commit(AsyncMock(), U)
    assert not _alive("stats")


@pytest.mark.asyncio
async def test_subscriber_evicts_on_trade_and_thesis_closed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.platform.event_bus import EventBus

    bus = EventBus()
    monkeypatch.setattr(cache_subscriber, "get_event_bus", lambda: bus)
    monkeypatch.setattr(cache_subscriber, "_registered", False)
    cache_subscriber.CacheSubscriber.register()

    _fill()
    await bus._dispatch(UserActionEvent(user_id=U, action_type="BUY", ticker="HPG"))
    assert not _alive("stats") and not _alive("thesis_detail", "1")

    _fill()
    await bus._dispatch(ThesisClosedEvent(thesis_id=2, user_id=U))
    assert not _alive("thesis_detail", "2") and _alive("thesis_detail", "1")
    assert not _alive("attention", "20")
