"""SQLAlchemy ORM models for the thesis segment.

Owner: thesis segment only.
No other segment imports these models directly;
they access thesis data through ThesisService or read via readmodel.
"""

from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from src.platform.db import Base

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _enum_values(x: Any) -> Any:
    """Return .value list for SAEnum so asyncpg binds lowercase strings."""
    return [e.value for e in x]


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class ThesisStatus(enum.StrEnum):
    ACTIVE = "active"
    INVALIDATED = "invalidated"
    CLOSED = "closed"
    PAUSED = "paused"
    WEAKENING = "weakening"  # thesis đang suy yếu nhưng chưa invalidated


class ThesisDirection(enum.StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class AssumptionStatus(enum.StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    UNCERTAIN = "uncertain"
    PENDING = "pending"
    NEEDS_MONITORING = "needs_monitoring"


class CatalystStatus(enum.StrEnum):
    PENDING = "pending"
    TRIGGERED = "triggered"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ReviewVerdict(enum.StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    WATCHLIST = "WATCHLIST"
    WEAKENING = "WEAKENING"  # thesis còn valid nhưng momentum suy yếu
    INVALIDATED = "INVALIDATED"  # AI judge kết luận thesis đã bị invalidated
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"  # không đủ data để ra verdict


class DecisionType(enum.StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    ADD = "ADD"
    REDUCE = "REDUCE"
    # Wave 1: AI pre-trade advisory verdict, persisted so the system can later
    # answer "khi AI khuyên AVOID mà user vẫn vào lệnh thì kết quả thế nào?".
    PRETRADE_ADVICE = "PRETRADE_ADVICE"


# DecisionLog.active_signal of a /pretrade Base rate card (PR 2E). A card states precedent
# statistics, not a direction, so it makes no prediction and never gets an outcome verdict.
CARD_ADVICE_SIGNAL = "BASE_RATE_CARD"


class OutcomeVerdict(enum.StrEnum):
    CORRECT = "CORRECT"
    INCORRECT = "INCORRECT"
    MIXED = "MIXED"


class RecommendationStatus(enum.StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Thesis(Base):
    __tablename__ = "theses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    ticker: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ThesisStatus] = mapped_column(
        SAEnum(ThesisStatus, values_callable=_enum_values),
        default=ThesisStatus.ACTIVE,
        index=True,
    )
    direction: Mapped[ThesisDirection | None] = mapped_column(
        SAEnum(ThesisDirection, values_callable=_enum_values),
        nullable=True,
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    # actual_entry_price: giá vào lệnh thực tế, được set tự động khi /buy execute.
    # Khác với entry_price (giá tham chiếu thesis gốc, immutable).
    # Chỉ set lần đầu tiên — không overwrite khi mua thêm (avg down).
    actual_entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # last_reviewed_at: timestamp of the latest ThesisReview for this thesis.
    # Source of truth: MAX(thesis_reviews.reviewed_at). Maintained by:
    #   - ThesisService.touch_reviewed_at() (MARK_REVIEWED events)
    #   - ThesisReviewService.create_review() (AI review completion)
    # Used by: snapshot stale detection, Wave 4 dedup guard.
    last_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    # last_judged_at: timestamp of the latest ThesisJudgeAgent verdict.
    # Maintained by: ai._log_thesis_judge_interaction().
    # Used by: Wave 4 dedup guard in ThesisJudgeAgent.run_batch().
    last_judged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # ── Kế hoạch nắm giữ (thesis.plan) ─────────────────────────────────────
    # review_by: hạn xem lại kế hoạch (mặc định 3 tháng sau khi tạo).
    # plan_*: kết quả lần kiểm tra kế hoạch gần nhất (PlanCheckService, sau đóng cửa).
    review_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    plan_light: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    plan_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_reasons: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list[str]
    plan_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Quantitative invalidation rules (migration 0016): JSON list of
    # stats.invalidation.InvalidationRule dumps, written only through
    # ThesisService.set_invalidation_rules (validated, no free text). NULL = none set.
    invalidation_rules: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)

    assumptions: Mapped[list[Assumption]] = relationship(
        back_populates="thesis", cascade="all, delete-orphan"
    )
    catalysts: Mapped[list[Catalyst]] = relationship(
        back_populates="thesis", cascade="all, delete-orphan"
    )
    snapshots: Mapped[list[ThesisSnapshot]] = relationship(
        back_populates="thesis", cascade="all, delete-orphan"
    )
    reviews: Mapped[list[ThesisReview]] = relationship(
        back_populates="thesis", cascade="all, delete-orphan"
    )
    # D-07 (owner approved): the decision journal outlives its thesis. Deleting a
    # thesis sets decision_logs.thesis_id to NULL (FK ON DELETE SET NULL, migration
    # 0011); no delete/delete-orphan cascade, and passive_deletes so the ORM does not
    # load the journal just to delete it.
    decision_logs: Mapped[list[DecisionLog]] = relationship(
        back_populates="thesis", cascade="save-update, merge", passive_deletes=True
    )

    @property
    def is_active(self) -> bool:
        return self.status == ThesisStatus.ACTIVE

    @property
    def upside_pct(self) -> float | None:
        """Upside % tinh tu entry_price (gia tham chieu cua thesis) toi target_price.

        Readmodel dung ``effective_entry`` (actual_entry_price neu co) nen tu tinh rieng;
        day la cong thuc thuan tuy cho domain/bot.
        """
        if self.target_price is not None and self.entry_price and self.entry_price > 0:
            return (self.target_price - self.entry_price) / self.entry_price * 100
        return None

    @property
    def invalid_assumption_count(self) -> int:
        """So assumption INVALID (yeu cau relationship da load)."""
        return sum(1 for a in (self.assumptions or []) if a.status == AssumptionStatus.INVALID)

    @property
    def triggered_catalyst_count(self) -> int:
        """So catalyst TRIGGERED (yeu cau relationship da load)."""
        return sum(1 for c in (self.catalysts or []) if c.status == CatalystStatus.TRIGGERED)

    @property
    def risk_reward(self) -> float | None:
        """Computed risk/reward ratio: upside / downside.

        Uses entry_price (thesis reference price) — not actual_entry_price.
        Returns None when any required price field is missing,
        or when downside <= 0 (stop_loss >= entry_price).
        """
        if (
            self.entry_price is not None
            and self.target_price is not None
            and self.stop_loss is not None
        ):
            upside = self.target_price - self.entry_price
            downside = self.entry_price - self.stop_loss
            if downside > 0:
                return round(upside / downside, 2)
        return None


class Assumption(Base):
    __tablename__ = "assumptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[AssumptionStatus] = mapped_column(
        SAEnum(AssumptionStatus, values_callable=_enum_values),
        default=AssumptionStatus.PENDING,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # check_key: mẫu "điều tôi tin" kiểm được bằng số liệu (thesis.plan.BELIEF_TEMPLATES);
    # NULL = điều tự ghi, người dùng tự kiểm.
    check_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    thesis: Mapped[Thesis] = relationship(back_populates="assumptions")


class Catalyst(Base):
    __tablename__ = "catalysts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text)
    expected_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[CatalystStatus] = mapped_column(
        SAEnum(CatalystStatus, values_callable=_enum_values),
        default=CatalystStatus.PENDING,
        index=True,
    )

    thesis: Mapped[Thesis] = relationship(back_populates="catalysts")


class ThesisSnapshot(Base):
    __tablename__ = "thesis_snapshots"
    # D-26: composite index for the real filter + order pattern (migration 0006).
    __table_args__ = (
        Index("ix_thesis_snapshots_thesis_snapshotted", "thesis_id", "snapshotted_at"),
        # S-14: one daily price snapshot per thesis per ICT day (migration 0010).
        # Review snapshots leave snapshot_date NULL and never conflict.
        Index("uq_thesis_snapshots_thesis_date", "thesis_id", "snapshot_date", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    price_at_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True)
    pnl_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_at_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True)
    snapshotted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    # S-14: ICT trading date of a daily *price* snapshot (thesis.snapshot job);
    # NULL on review snapshots written by review_service.
    snapshot_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    score_breakdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    conviction_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    thesis: Mapped[Thesis] = relationship(back_populates="snapshots")


class ThesisReview(Base):
    __tablename__ = "thesis_reviews"
    # D-26: composite index for the real filter + order pattern (migration 0006).
    __table_args__ = (Index("ix_thesis_reviews_thesis_reviewed", "thesis_id", "reviewed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    verdict: Mapped[ReviewVerdict] = mapped_column(
        SAEnum(ReviewVerdict, values_callable=_enum_values), index=True
    )
    confidence: Mapped[float] = mapped_column(Float)
    reasoning: Mapped[str] = mapped_column(Text)
    risk_signals: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_watch_items: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    reviewed_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    thesis: Mapped[Thesis] = relationship(back_populates="reviews")
    recommendations: Mapped[list[ReviewRecommendation]] = relationship(
        back_populates="review", cascade="all, delete-orphan"
    )


class ReviewRecommendation(Base):
    __tablename__ = "review_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey("thesis_reviews.id", ondelete="CASCADE"), index=True
    )
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[RecommendationStatus] = mapped_column(
        SAEnum(RecommendationStatus, values_callable=_enum_values),
        default=RecommendationStatus.PENDING,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Wave 2: store AI-suggested updated timeline for DELAYED catalysts
    updated_timeline: Mapped[str | None] = mapped_column(Text, nullable=True)

    review: Mapped[ThesisReview] = relationship(back_populates="recommendations")


class DecisionLog(Base):
    __tablename__ = "decision_logs"
    # D-26: composite index for the real filter + order pattern (migration 0006).
    __table_args__ = (
        Index("ix_decision_logs_user_type_at", "user_id", "decision_type", "decision_at"),
        # A-23: one execution signal per source reference (migration 0009). NULL
        # source_ref (manual / API decisions) never conflicts.
        Index(
            "uq_decision_logs_user_source_ref_type",
            "user_id",
            "source_ref",
            "decision_type",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Nullable since Wave 1: PRETRADE_ADVICE rows may exist for a ticker the
    # user has no thesis on yet (the most common /pretrade usage). Execution
    # decisions (BUY/SELL/...) always carry a real thesis_id.
    thesis_id: Mapped[int | None] = mapped_column(
        ForeignKey("theses.id", ondelete="SET NULL"), index=True, nullable=True
    )
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    ticker: Mapped[str] = mapped_column(String(20), index=True)
    decision_type: Mapped[DecisionType] = mapped_column(
        SAEnum(DecisionType, values_callable=_enum_values), index=True
    )
    decision_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    price_at_decision: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Khối lượng (số CP) — ngữ cảnh, không dùng tính P&L. Cột đã có từ migration
    # 20260529_0035 nhưng ORM thiếu khai báo → DecisionLog(quantity=...) TypeError (P2a).
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thesis_score_at_decision: Mapped[float | None] = mapped_column(Float, nullable=True)
    thesis_health_score_at_decision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_signal: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # A-23: idempotency key of the originating system, e.g. "discord:<message_id>".
    source_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    brief_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str] = mapped_column(Text)
    review_horizon_days: Mapped[int] = mapped_column(Integer, default=30)
    outcome_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_pnl_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    outcome_verdict: Mapped[OutcomeVerdict | None] = mapped_column(
        SAEnum(OutcomeVerdict, values_callable=_enum_values), nullable=True, index=True
    )
    key_lesson: Mapped[str | None] = mapped_column(Text, nullable=True)
    pattern_detected: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # S-13: AI lesson work state, independent of outcome evaluation (the 15:05 outcome
    # filler evaluates most rows before the 15:15 replay runs).
    # pending | running | done | failed (gave up after max attempts) | skipped (legacy)
    lesson_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    lesson_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    lesson_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # P2b — nối quyết định/lệnh thật với đúng lời khuyên pretrade (thay vì cửa sổ 3 ngày).
    # Trên row thực thi (BUY/SELL/…): advice_id → PRETRADE_ADVICE đã xem trước khi làm.
    # Trên row PRETRADE_ADVICE: lệnh dự kiến + AI có khuyến nghị thực hiện không.
    advice_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("decision_logs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    advice_action: Mapped[str | None] = mapped_column(String(10), nullable=True)
    advice_proceed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Wave E3b — chỉ cho PRETRADE_ADVICE: user có làm theo lời khuyên không.
    adherence: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )  # followed_advice | ignored_advice
    adherence_action_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    thesis: Mapped[Thesis | None] = relationship(back_populates="decision_logs")
