"""Scheduled briefing jobs (owner: briefing). The bot only registers the times.

Calling the listener directly (instead of publishing BriefingRequestedEvent and
returning immediately) lets the job runner record the real outcome: a failed or
undelivered brief is marked failed in ``job_runs`` and can be caught up (S-08).
"""

from __future__ import annotations

from src.platform.logging import get_logger

logger = get_logger(__name__)


class BriefingNotConfigured(RuntimeError):
    pass


async def run_scheduled_brief(phase: str) -> None:
    from src.platform.bootstrap import get_briefing_listener  # noqa: PLC0415

    listener = get_briefing_listener()
    if listener is None:
        raise BriefingNotConfigured("briefing listener not initialised (SCHEDULER_USER_ID?)")
    await listener.run(phase, triggered_by="scheduler")
