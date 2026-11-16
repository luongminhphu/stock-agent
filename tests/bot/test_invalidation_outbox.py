"""Thesis invalidation alert end-to-end through the outbox: enqueue → worker → Discord."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.bot.invalidation_subscriber import InvalidationSubscriber
from src.bot.scheduler import OutboxWorker
from src.platform.outbox import (
    OutboxMessage,
    enqueue_outbox,
    outbox_handlers,
    reset_outbox_handlers,
)
from src.thesis.notifications import THESIS_INVALIDATED_KIND

_PAYLOAD = {
    "thesis_id": "12",
    "review_id": 77,
    "symbol": "fpt",
    "trigger_description": "Margin collapse",
    "invalidation_score": 0.9,
}


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_outbox_handlers()
    yield
    reset_outbox_handlers()


def _subscriber(channel: object | None) -> InvalidationSubscriber:
    client = MagicMock()
    client.get_channel.return_value = channel
    sub = InvalidationSubscriber(channel_id=123)
    sub.set_client(client)
    sub.register()
    return sub


async def test_register_wires_outbox_handler() -> None:
    sub = _subscriber(MagicMock())
    assert outbox_handlers()[THESIS_INVALIDATED_KIND] == sub.deliver


async def test_worker_delivers_invalidation_embed_once(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await enqueue_outbox(s, THESIS_INVALIDATED_KIND, "12:2026-11-16T03", _PAYLOAD)
        await s.commit()
    channel = MagicMock()
    channel.send = AsyncMock()
    _subscriber(channel)

    worker = OutboxWorker(MagicMock(), session_factory=factory)
    assert (await worker.run_once())["sent"] == 1
    assert (await worker.run_once())["sent"] == 0  # marked sent → not resent

    channel.send.assert_awaited_once()
    embed = channel.send.await_args.kwargs["embed"]
    assert embed.title == "🚨 Thesis invalidated — FPT"
    assert embed.colour.value == 0xE74C3C
    assert "thesis_id: 12" in embed.footer.text


async def test_missing_channel_is_retried_not_lost(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await enqueue_outbox(s, THESIS_INVALIDATED_KIND, "12:2026-11-16T03", _PAYLOAD)
        await s.commit()
    _subscriber(None)  # channel not resolvable (cache not ready)

    stats = await OutboxWorker(MagicMock(), session_factory=factory).run_once()
    assert stats["failed"] == 1
    async with factory() as s:
        row = (await s.execute(select(OutboxMessage))).scalar_one()
    assert row.sent_at is None and row.attempts == 1
    assert "channel 123 not found" in (row.last_error or "")


async def test_discord_error_propagates_for_retry() -> None:
    channel = MagicMock()
    channel.send = AsyncMock(side_effect=RuntimeError("503"))
    sub = _subscriber(channel)
    with pytest.raises(RuntimeError):
        await sub.deliver(dict(_PAYLOAD))
