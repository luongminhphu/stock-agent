"""publish_after_commit: events reach the bus only when the transaction commits."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.platform.event_bus import EventBus, publish_after_commit
from src.platform.events import ThesisClosedEvent


def _event(thesis_id: int = 1) -> ThesisClosedEvent:
    return ThesisClosedEvent(thesis_id=thesis_id, user_id="u", ticker="FPT", close_reason="closed")


async def test_event_enqueued_only_after_commit(engine):
    bus = EventBus()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        publish_after_commit(session, _event(), bus=bus)
        assert bus._queue.qsize() == 0  # nothing visible before commit
        await session.commit()
    assert bus._queue.qsize() == 1


async def test_event_dropped_on_rollback(engine):
    bus = EventBus()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        publish_after_commit(session, _event(), bus=bus)
        await session.rollback()
        # a later commit in the same session must not resurrect the dropped event
        await session.execute(text("SELECT 1"))
        await session.commit()
    assert bus._queue.qsize() == 0


async def test_event_dropped_when_session_closed_without_commit(engine):
    bus = EventBus()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        publish_after_commit(session, _event(), bus=bus)
    assert bus._queue.qsize() == 0


async def test_dedup_key_applies_at_commit_time(engine):
    bus = EventBus()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        publish_after_commit(session, _event(), dedup_key="t1", bus=bus)
        publish_after_commit(session, _event(), dedup_key="t1", bus=bus)
        await session.commit()
    assert bus._queue.qsize() == 1


async def test_spawn_after_commit_runs_only_after_commit(engine):
    import asyncio

    from src.platform.event_bus import spawn_after_commit

    ran: list[str] = []

    async def job() -> None:
        ran.append("x")

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        spawn_after_commit(session, job)
        await asyncio.sleep(0)
        assert ran == []  # not before commit
        await session.commit()
    await asyncio.sleep(0)
    assert ran == ["x"]


async def test_spawn_after_commit_dropped_on_rollback(engine):
    import asyncio

    from src.platform.event_bus import spawn_after_commit

    ran: list[str] = []

    async def job() -> None:
        ran.append("x")

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text("SELECT 1"))
        spawn_after_commit(session, job)
        await session.rollback()
        await session.execute(text("SELECT 1"))
        await session.commit()
    await asyncio.sleep(0)
    assert ran == []
