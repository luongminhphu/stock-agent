"""StatsService — KPI tong quan cho dashboard.

Owner: readmodel segment.
Responsibility: get_stats() only — open theses, verdict distribution, risky count, catalyst count.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.logging import get_logger

logger = get_logger(__name__)

_VN_OFFSET = timedelta(hours=7)
_VN_TZ = "Asia/Ho_Chi_Minh"

# Thesis chưa được review trong N ngày → coi là "stale"
_STALE_REVIEW_DAYS = 14


def _today_ict() -> date:
    """Today's date in Indochina Time (UTC+7) — matches user-visible calendar."""
    return (datetime.now(UTC) + _VN_OFFSET).date()


class StatsService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_stats(self, user_id: str) -> dict[str, Any]:
        from src.thesis.models import (
            Catalyst,
            CatalystStatus,
            Thesis,
            ThesisReview,
            ThesisStatus,
        )

        # D-25: 2 round-trips instead of 8 — one conditional-aggregate query over the
        # user's theses (plus uncorrelated scalar subqueries for reviews/catalysts) and
        # one for the latest-verdict distribution.
        now_utc = datetime.now(UTC)
        today_start_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)

        # Use ICT date for boundary so "today" matches Vietnamese calendar,
        # not UTC date (which may be behind by up to 7 hours).
        # func.timezone converts TIMESTAMPTZ → local timestamp before extracting DATE.
        today_ict = _today_ict()
        in_7d_ict = today_ict + timedelta(days=7)
        upcoming_7d_subq = (
            select(func.count(Catalyst.id))
            .join(Thesis, Thesis.id == Catalyst.thesis_id)
            .where(
                Thesis.user_id == user_id,
                Thesis.status == ThesisStatus.ACTIVE,
                Catalyst.status == CatalystStatus.PENDING,
                Catalyst.expected_date.isnot(None),
                func.date(func.timezone(_VN_TZ, Catalyst.expected_date)).between(
                    today_ict, in_7d_ict
                ),
            )
            .correlate(None)
            .scalar_subquery()
        )
        user_reviews = (
            select(ThesisReview.id)
            .join(Thesis, Thesis.id == ThesisReview.thesis_id)
            .where(Thesis.user_id == user_id)
            .correlate(None)
        )
        total_reviews_subq = (
            select(func.count()).select_from(user_reviews.subquery()).scalar_subquery()
        )
        reviews_today_subq = (
            select(func.count())
            .select_from(user_reviews.where(ThesisReview.reviewed_at >= today_start_utc).subquery())
            .scalar_subquery()
        )

        # Thesis active/paused chưa có review nào trong _STALE_REVIEW_DAYS ngày gần nhất.
        # Dùng để highlight "cần review gấp" trên dashboard.
        stale_cutoff = now_utc - timedelta(days=_STALE_REVIEW_DAYS)
        # thesis_id đã có ít nhất 1 review trong window gần đây (thesis_id is NOT NULL,
        # so the LEFT JOIN … IS NULL below is equivalent to the former NOT IN).
        reviewed_recently_subq = (
            select(ThesisReview.thesis_id)
            .where(ThesisReview.reviewed_at >= stale_cutoff)
            .distinct()
            .subquery()
        )

        is_active = Thesis.status == ThesisStatus.ACTIVE
        counts = (
            await self._session.execute(
                select(
                    func.count(Thesis.id).filter(is_active).label("open_count"),
                    func.count(Thesis.id)
                    .filter(Thesis.status == ThesisStatus.PAUSED)
                    .label("paused_count"),
                    func.count(Thesis.id)
                    .filter(is_active, or_(Thesis.score < 40, Thesis.score.is_(None)))
                    .label("risky"),
                    func.count(Thesis.id)
                    .filter(
                        Thesis.status.in_([ThesisStatus.ACTIVE, ThesisStatus.PAUSED]),
                        reviewed_recently_subq.c.thesis_id.is_(None),
                    )
                    .label("stale_count"),
                    upcoming_7d_subq.label("upcoming_7d"),
                    total_reviews_subq.label("total_reviews"),
                    reviews_today_subq.label("reviews_today"),
                )
                .select_from(Thesis)
                .outerjoin(
                    reviewed_recently_subq,
                    reviewed_recently_subq.c.thesis_id == Thesis.id,
                )
                .where(Thesis.user_id == user_id)
            )
        ).one()
        open_count = counts.open_count or 0
        paused_count = counts.paused_count or 0
        risky = counts.risky or 0
        stale_count = counts.stale_count or 0
        upcoming_7d = counts.upcoming_7d or 0
        total_reviews = counts.total_reviews or 0
        reviews_today = counts.reviews_today or 0

        latest_review_subq = (
            select(
                ThesisReview.thesis_id,
                ThesisReview.verdict,
                func.row_number()
                .over(
                    partition_by=ThesisReview.thesis_id,
                    order_by=ThesisReview.reviewed_at.desc(),
                )
                .label("rn"),
            )
            .join(Thesis, Thesis.id == ThesisReview.thesis_id)
            .where(
                Thesis.user_id == user_id,
                Thesis.status == ThesisStatus.ACTIVE,
            )
            .subquery()
        )
        verdict_rows = (
            await self._session.execute(
                select(
                    latest_review_subq.c.verdict,
                    func.count().label("cnt"),
                )
                .where(latest_review_subq.c.rn == 1)
                .group_by(latest_review_subq.c.verdict)
            )
        ).all()
        verdict_map: dict[str, int] = {str(r.verdict): r.cnt for r in verdict_rows}

        return {
            "open_theses": open_count,
            "paused_theses": paused_count,
            "verdict": {
                "BULLISH": verdict_map.get("BULLISH", 0),
                "BEARISH": verdict_map.get("BEARISH", 0),
                "NEUTRAL": verdict_map.get("NEUTRAL", 0),
                "WATCHLIST": verdict_map.get("WATCHLIST", 0),
            },
            "risky_theses": risky,
            "upcoming_catalysts_7d": upcoming_7d,
            "total_reviews": total_reviews,
            "reviews_today": reviews_today,
            "stale_review_count": stale_count,
            "stale_review_days": _STALE_REVIEW_DAYS,
        }
