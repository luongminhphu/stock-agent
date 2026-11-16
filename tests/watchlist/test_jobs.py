"""watchlist.jobs.deliver_due_reminders — send, then mark sent; no channel → nothing marked."""

from __future__ import annotations

from src.platform.db import AsyncSessionLocal
from src.watchlist import ReminderFrequency
from src.watchlist.dtos import AddToWatchlistInput
from src.watchlist.jobs import deliver_due_reminders
from src.watchlist.reminder_service import ReminderService
from src.watchlist.service import WatchlistService


async def _daily_reminder(user_id: str, ticker: str) -> None:
    async with AsyncSessionLocal() as s:
        item = await WatchlistService(s).add(AddToWatchlistInput(user_id=user_id, ticker=ticker))
        await ReminderService(s).upsert(user_id, item, frequency=ReminderFrequency.DAILY)
        await s.commit()


async def test_sends_due_reminders_once_and_marks_them_sent() -> None:
    await _daily_reminder("u1", "FPT")
    await _daily_reminder("someone-else", "HPG")
    sent: list[str] = []

    async def send(ticker: str) -> None:
        sent.append(ticker)

    assert await deliver_due_reminders("u1", "daily", lambda: send) == 1
    assert sent == ["FPT"]
    # Marked sent → not due again today.
    assert await deliver_due_reminders("u1", "daily", lambda: send) == 0
    assert sent == ["FPT"]


async def test_no_channel_returns_none_and_keeps_reminder_due() -> None:
    await _daily_reminder("u1", "FPT")
    assert await deliver_due_reminders("u1", "daily", lambda: None) is None

    calls: list[str] = []

    async def send(ticker: str) -> None:
        calls.append(ticker)

    assert await deliver_due_reminders("u1", "daily", lambda: send) == 1
    assert calls == ["FPT"]


async def test_nothing_due_does_not_open_the_channel() -> None:
    def open_sender():  # type: ignore[no-untyped-def]
        raise AssertionError("channel must not be opened when nothing is due")

    assert await deliver_due_reminders("u1", "weekly", open_sender) == 0
