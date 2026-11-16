"""S-05 — closing the bot stops the schedulers and runs platform.shutdown()."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import discord
import pytest

from src.bot.app import StockAgentBot


class _Sched:
    def __init__(self, log: list[str], name: str, fail: bool = False) -> None:
        self.log, self.name, self.fail = log, name, fail

    def start(self) -> None:
        self.log.append(f"start:{self.name}")

    def stop(self) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.log.append(f"stop:{self.name}")


@pytest.mark.anyio
async def test_close_stops_schedulers_then_shuts_down_once() -> None:
    log: list[str] = []
    bot = StockAgentBot(command_prefix="/", intents=discord.Intents.none())
    bot.keep(_Sched(log, "a"))
    bot.keep(_Sched(log, "bad", fail=True))  # one failure must not block the rest
    bot.keep(_Sched(log, "c"))
    with patch("src.bot.app.shutdown", new=AsyncMock()) as down:
        await bot.close()
        await bot.close()  # idempotent
    assert log == ["start:a", "start:bad", "start:c", "stop:c", "stop:a"]
    down.assert_awaited_once()


@pytest.mark.anyio
async def test_platform_shutdown_drains_bus_and_closes_ai_client() -> None:
    from src.platform import bootstrap
    from src.platform.event_bus import EventBus

    bus = EventBus()
    await bus.start()
    client = AsyncMock()
    with (
        patch("src.platform.event_bus.get_event_bus", return_value=bus),
        patch.object(bootstrap.container, "ai_client", client),
        patch.object(bootstrap.container, "snapshot_scheduler", None),
    ):
        await bootstrap.shutdown()
    assert bus._running is False
    client.aclose.assert_awaited_once()
