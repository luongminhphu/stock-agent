"""OutboxWorker (bot): one round delivers registered kinds through platform.outbox."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.bot.scheduler import OutboxWorker
from src.platform.outbox import enqueue_outbox, register_outbox_handler, reset_outbox_handlers


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_outbox_handlers()
    yield
    reset_outbox_handlers()


async def test_run_once_delivers_registered_kind(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {"n": 1})
        await s.commit()

    seen: list[dict[str, Any]] = []

    async def handler(payload: dict[str, Any]) -> None:
        seen.append(payload)

    register_outbox_handler("discord.test", handler)
    worker = OutboxWorker(MagicMock(), session_factory=factory)
    assert (await worker.run_once())["sent"] == 1
    assert seen == [{"n": 1}]


async def test_run_once_never_raises() -> None:
    worker = OutboxWorker(MagicMock(), session_factory=MagicMock())
    with patch("src.platform.outbox.run_outbox_once", side_effect=RuntimeError("db down")):
        assert await worker.run_once() == {"sent": 0, "failed": 0, "gave_up": 0}
