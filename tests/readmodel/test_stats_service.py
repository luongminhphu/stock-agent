"""D-25 — ``StatsService.get_stats`` numbers on a fixed fixture.

The 8 sequential count round-trips were folded into 2 queries (conditional aggregation);
this test was written against the old implementation first and pins identical numbers.

``get_stats`` uses PostgreSQL ``timezone()``; on SQLite a stand-in (fixed +7h, which is
what Asia/Ho_Chi_Minh is — no DST) is registered on the connection.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.readmodel.stats_service import StatsService
from src.thesis.models import (
    Catalyst,
    CatalystStatus,
    ReviewVerdict,
    Thesis,
    ThesisReview,
    ThesisStatus,
)

USER = "stats_user"
OTHER = "someone_else"


async def _register_sqlite_timezone(session: AsyncSession) -> None:
    conn = await session.connection()
    if conn.dialect.name != "sqlite":
        return

    def _tz(_zone: str, ts: str | None) -> str | None:
        if ts is None:
            return None
        dt = datetime.fromisoformat(ts) + timedelta(hours=7)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    await conn.run_sync(lambda c: c.connection.dbapi_connection.create_function("timezone", 2, _tz))


def _thesis(user: str, ticker: str, status: ThesisStatus, score: float | None) -> Thesis:
    return Thesis(user_id=user, ticker=ticker, title=ticker, status=status, score=score)


def _review(thesis: Thesis, verdict: ReviewVerdict, at: datetime) -> ThesisReview:
    return ThesisReview(
        thesis=thesis, verdict=verdict, confidence=0.5, reasoning="r", reviewed_at=at
    )


def _cat(thesis: Thesis, status: CatalystStatus, in_days: float | None) -> Catalyst:
    expected = None if in_days is None else datetime.now(UTC) + timedelta(days=in_days)
    return Catalyst(thesis=thesis, description="c", status=status, expected_date=expected)


async def _fixture(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    a1 = _thesis(USER, "AAA", ThesisStatus.ACTIVE, 80)  # healthy, reviewed today
    a2 = _thesis(USER, "BBB", ThesisStatus.ACTIVE, 30)  # risky, stale review
    a3 = _thesis(USER, "CCC", ThesisStatus.ACTIVE, None)  # risky (no score), never reviewed
    p1 = _thesis(USER, "DDD", ThesisStatus.PAUSED, 10)  # paused, stale (no review)
    p2 = _thesis(USER, "EEE", ThesisStatus.PAUSED, 50)  # paused, reviewed recently
    c1 = _thesis(USER, "FFF", ThesisStatus.CLOSED, 5)  # closed: only in review counts
    o1 = _thesis(OTHER, "AAA", ThesisStatus.ACTIVE, 10)  # other user: never counted
    session.add_all([a1, a2, a3, p1, p2, c1, o1])
    session.add_all(
        [
            _review(a1, ReviewVerdict.BEARISH, now - timedelta(days=30)),
            _review(a1, ReviewVerdict.BULLISH, now),  # latest for a1
            _review(a2, ReviewVerdict.NEUTRAL, now - timedelta(days=20)),
            _review(p2, ReviewVerdict.WATCHLIST, now - timedelta(days=2)),  # not active
            _review(c1, ReviewVerdict.BEARISH, now),
            _review(o1, ReviewVerdict.BULLISH, now),
        ]
    )
    session.add_all(
        [
            _cat(a1, CatalystStatus.PENDING, 3),
            _cat(a2, CatalystStatus.PENDING, 5),
            _cat(a2, CatalystStatus.PENDING, 30),  # outside 7d
            _cat(a3, CatalystStatus.TRIGGERED, 2),  # not pending
            _cat(a3, CatalystStatus.PENDING, None),  # no date
            _cat(p1, CatalystStatus.PENDING, 1),  # paused thesis
            _cat(o1, CatalystStatus.PENDING, 1),  # other user
        ]
    )
    await session.flush()


async def test_get_stats_numbers(session: AsyncSession) -> None:
    await _register_sqlite_timezone(session)
    await _fixture(session)

    stats = await StatsService(session).get_stats(USER)

    assert stats == {
        "open_theses": 3,
        "paused_theses": 2,
        "verdict": {"BULLISH": 1, "BEARISH": 0, "NEUTRAL": 1, "WATCHLIST": 0},
        "risky_theses": 2,
        "upcoming_catalysts_7d": 2,
        "total_reviews": 5,
        "reviews_today": 2,
        "stale_review_count": 3,
        "stale_review_days": 14,
    }


async def test_get_stats_empty_user(session: AsyncSession) -> None:
    await _register_sqlite_timezone(session)

    stats = await StatsService(session).get_stats("nobody")

    assert stats["open_theses"] == 0
    assert stats["paused_theses"] == 0
    assert stats["risky_theses"] == 0
    assert stats["verdict"] == {"BULLISH": 0, "BEARISH": 0, "NEUTRAL": 0, "WATCHLIST": 0}
    assert stats["upcoming_catalysts_7d"] == 0
    assert stats["total_reviews"] == 0
    assert stats["stale_review_count"] == 0
