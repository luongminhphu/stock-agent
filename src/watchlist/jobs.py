"""Scheduled watchlist jobs (owner: watchlist). The bot only registers the times.

Each function opens its own session, runs the use-case and commits. Errors
propagate to the caller (the bot task wrapped by ``@guarded``), which records
them in the scheduler monitor. Discord delivery stays in the bot adapter; jobs
that send per-item messages take a sender callback from the bot.

Log event names keep their historical ``scheduler.*`` prefix so dashboards and
alerts built on them keep working.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from src.platform.db import AsyncSessionLocal
from src.platform.logging import get_logger

logger = get_logger(__name__)

# Sends one reminder (by ticker) to the delivery channel.
ReminderSender = Callable[[str], Awaitable[None]]


# ---------------------------------------------------------------------------
# watchlist.scan (every 15 min in market hours)
# ---------------------------------------------------------------------------


async def reactivate_cooled_down_alerts(user_id: str, *, cooldown_hours: Any) -> None:
    """Re-arm auto_reactivate alerts past their cooldown (isolated commit, never raises)."""
    try:
        from src.watchlist.alert_service import AlertService  # noqa: PLC0415

        async with AsyncSessionLocal() as reactivate_session:
            alert_svc = AlertService(reactivate_session)
            reactivated = await alert_svc.reactivate_cooled_down(
                user_id,
                cooldown_hours=cooldown_hours,
            )
            await reactivate_session.commit()
        if reactivated:
            logger.info(
                "scheduler.scan.alerts_reactivated",
                count=len(reactivated),
                tickers=[a.ticker for a in reactivated],
            )
    except Exception as exc:
        logger.warning("scheduler.scan.reactivate_failed", error=str(exc))


async def scan_watchlist(user_id: str) -> Any:
    """Run one watchlist scan for ``user_id``; returns the ScanResult."""
    from src.platform.bootstrap import (  # noqa: PLC0415
        get_quote_service,
        get_ticker_context_service,
    )
    from src.thesis.ticker_direction_query import TickerDirectionQuery  # noqa: PLC0415
    from src.watchlist.scan_service import ScanService  # noqa: PLC0415
    from src.watchlist.thesis_score_query import ThesisScoreQuery  # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        svc = ScanService(
            session=session,
            quote_service=get_quote_service(),
            ticker_direction_query=TickerDirectionQuery(session),
            thesis_score_query=ThesisScoreQuery(session),
            ticker_context_service=get_ticker_context_service(),
        )
        result = await svc.scan_user(user_id)
        await session.commit()
    return result


# ---------------------------------------------------------------------------
# reminder.daily / reminder.weekly (08:00 ICT)
# ---------------------------------------------------------------------------


async def deliver_due_reminders(
    user_id: str,
    frequency: str,
    open_sender: Callable[[], ReminderSender | None],
) -> int | None:
    """Send the user's due reminders of ``frequency`` and mark them sent.

    ``open_sender`` is called only when there is something to send; it returns
    ``None`` when the delivery channel is unavailable. Returns the number of
    reminders sent (0 when none are due) or ``None`` when nothing could be
    delivered. Reminders are marked sent only after their message went out.
    """
    from src.watchlist import ReminderFrequency  # noqa: PLC0415
    from src.watchlist.reminder_service import ReminderService  # noqa: PLC0415

    # mypy M2: the bot used to call svc.get_due_reminders(...) — a method that does
    # not exist (ReminderService only has list_due/mark_sent) → the job always failed.
    async with AsyncSessionLocal() as session:
        svc = ReminderService(session)
        due = await svc.list_due(frequencies=[ReminderFrequency(frequency)])
        reminders = [r for r in due if str(r.user_id) == str(user_id)]

        if not reminders:
            return 0

        send = open_sender()
        if send is None:
            return None

        for reminder in reminders:
            ticker = getattr(reminder.watchlist_item, "ticker", "?")
            await send(str(ticker))
            await svc.mark_sent(reminder)
        await session.commit()
    return len(reminders)


# ---------------------------------------------------------------------------
# proactive_watch.* (09:15, 11:15, 14:15 ICT)
# ---------------------------------------------------------------------------


async def request_proactive_watch(user_id: str, phase: str) -> None:
    """Emit ProactiveWatchRequestedEvent; watchlist.ProactiveWatchListener does the scan."""
    from src.platform.event_bus import get_event_bus  # noqa: PLC0415
    from src.platform.events import ProactiveWatchRequestedEvent  # noqa: PLC0415

    bus = get_event_bus()
    await bus.publish(
        ProactiveWatchRequestedEvent(
            user_id=user_id,
            phase=phase,
            triggered_by="scheduler",
        )
    )
    logger.info("scheduler.proactive_watch.event_emitted", phase=phase)
