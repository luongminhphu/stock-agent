"""S-13 — /run_replay_scheduler runs through the job runner and hides exceptions."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import src.platform.scheduling as scheduling
from src.bot.commands import scheduler_trigger
from src.bot.commands.scheduler_trigger import SchedulerTriggerCog


def _interaction() -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = MagicMock()
    interaction.user.id = 1
    interaction.response = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done.return_value = True
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.fixture
def cog(monkeypatch: pytest.MonkeyPatch) -> SchedulerTriggerCog:
    monkeypatch.setattr(scheduler_trigger, "is_owner", lambda _uid: True)
    return SchedulerTriggerCog(MagicMock())


async def test_manual_replay_goes_through_run_job(
    cog: SchedulerTriggerCog, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    real_run_job = scheduling.run_job

    async def _spy(spec, body, **kw):  # type: ignore[no-untyped-def]
        seen.append(spec.name)
        return await real_run_job(spec, body, **kw)

    monkeypatch.setattr(scheduling, "run_job", _spy)
    monkeypatch.setattr("src.thesis.jobs.run_decision_replay", AsyncMock(return_value=[]))

    interaction = _interaction()
    await SchedulerTriggerCog.run_replay_scheduler.callback(cog, interaction)

    assert seen == ["decision.replay.manual"]
    embed = interaction.followup.send.call_args.kwargs["embed"]
    assert "chạy xong" in embed.title


async def test_manual_replay_failure_does_not_leak_exception_text(
    cog: SchedulerTriggerCog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "src.thesis.jobs.run_decision_replay",
        AsyncMock(side_effect=RuntimeError("postgres://secret@db")),
    )
    interaction = _interaction()
    await SchedulerTriggerCog.run_replay_scheduler.callback(cog, interaction)

    embed = interaction.followup.send.call_args.kwargs["embed"]
    assert "secret" not in (embed.description or "")
    assert "thất bại" in embed.title
