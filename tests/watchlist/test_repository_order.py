"""list_for_user order must be deterministic: priority, then newest first.

Regression: added_at has one-second resolution on SQLite (and equal timestamps are
possible on Postgres for bulk inserts). Without a tie-breaker, two items added in
the same second came back in an arbitrary order, which made
tests/integration/test_briefing_service.py flaky on CI.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.watchlist.models import WatchlistItem
from src.watchlist.repository import WatchlistRepository

T0 = datetime(2026, 11, 14, 8, 0, tzinfo=UTC)


async def _seed(session, rows):
    for ticker, added_at, priority in rows:
        session.add(
            WatchlistItem(user_id="u1", ticker=ticker, added_at=added_at, priority=priority)
        )
    await session.flush()


async def test_same_second_newest_insert_first(session):
    await _seed(session, [("HPG", T0, 100), ("VCB", T0, 100), ("FPT", T0, 100)])
    items = await WatchlistRepository(session).list_for_user("u1")
    assert [i.ticker for i in items] == ["FPT", "VCB", "HPG"]


async def test_different_times_newest_first_and_priority_wins(session):
    await _seed(
        session,
        [
            ("HPG", T0, 100),
            ("VCB", T0 + timedelta(seconds=1), 100),
            ("SSI", T0 - timedelta(days=1), 10),  # higher priority (lower number) beats recency
        ],
    )
    items = await WatchlistRepository(session).list_for_user("u1")
    assert [i.ticker for i in items] == ["SSI", "VCB", "HPG"]
