"""SQLAlchemy ORM models for the watchlist segment.

Owner: watchlist segment only.
Other segments access watchlist data through WatchlistService,
never by importing these models directly.
"""

from __future__ import annotations

import enum
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func, text

from src.platform.db import Base

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

_values = lambda x: [e.value for e in x]  # noqa: E731


class AlertConditionType(enum.StrEnum):
    PRICE_ABOVE = "price_above"
    PRICE_BELOW = "price_below"
    CHANGE_PCT_UP = "change_pct_up"
    CHANGE_PCT_DOWN = "change_pct_down"
    VOLUME_SPIKE = "volume_spike"
    THESIS_TRIGGER = "thesis_trigger"  # narrative watch rule từ review_outcome_reactor


class AlertStatus(enum.StrEnum):
    ACTIVE = "active"
    TRIGGERED = "triggered"
    DISMISSED = "dismissed"
    EXPIRED = "expired"


class ReminderFrequency(enum.StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    ON_SIGNAL = "on_signal"


# ---------------------------------------------------------------------------
# WatchlistItem
# ---------------------------------------------------------------------------


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("user_id", "ticker", name="uq_watchlist_user_ticker"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    ticker: Mapped[str] = mapped_column(String(10), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    thesis_id: Mapped[int | None] = mapped_column(Integer, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    # snoozed_until: when set, AI signals for this ticker are suppressed until
    # this UTC timestamp. Signal rankers and BriefingService skip items where
    # snoozed_until > now. Set by WatchlistService.snooze().
    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    alerts: Mapped[list[Alert]] = relationship(
        back_populates="watchlist_item", cascade="all, delete-orphan"
    )
    reminder: Mapped[Reminder | None] = relationship(
        back_populates="watchlist_item",
        cascade="all, delete-orphan",
        uselist=False,
    )

    def __repr__(self) -> str:
        return f"<WatchlistItem user={self.user_id} ticker={self.ticker}>"

    @property
    def is_snoozed(self) -> bool:
        """True when AI signals for this ticker are currently suppressed."""
        if self.snoozed_until is None:
            return False
        now = datetime.now(UTC)
        # Normalise to aware datetime in case DB returns naive UTC
        until = (
            self.snoozed_until
            if self.snoozed_until.tzinfo is not None
            else self.snoozed_until.replace(tzinfo=UTC)
        )
        return until > now


# ---------------------------------------------------------------------------
# Alert
# ---------------------------------------------------------------------------


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        # Covers the most common read pattern:
        # WHERE user_id = ? AND status = 'TRIGGERED' ORDER BY triggered_at DESC
        Index("ix_alerts_user_status_triggered", "user_id", "status", "triggered_at"),
        # D-33: at most one open alert per (user, dedup_key) — closes the
        # check-then-insert race in ReviewOutcomeReactor (migration 0013).
        Index(
            "uq_alerts_user_dedup_key_open",
            "user_id",
            "dedup_key",
            unique=True,
            postgresql_where=text("status IN ('active', 'triggered')"),
            sqlite_where=text("status IN ('active', 'triggered')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    ticker: Mapped[str] = mapped_column(String(10), nullable=False)
    watchlist_item_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("watchlist_items.id", ondelete="CASCADE"), index=True
    )
    condition_type: Mapped[AlertConditionType] = mapped_column(
        SAEnum(
            AlertConditionType,
            name="alertconditiontype",
            create_constraint=False,
            values_callable=_values,
        ),
        nullable=False,
    )
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[AlertStatus] = mapped_column(
        SAEnum(
            AlertStatus,
            name="alertstatus",
            create_constraint=False,
            values_callable=_values,
        ),
        nullable=False,
        default=AlertStatus.ACTIVE,
    )
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_price: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    auto_reactivate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # --- Thesis trigger rule fields (nullable — only set for THESIS_TRIGGER alerts) ---
    label: Mapped[str | None] = mapped_column(String(256), nullable=True)
    thesis_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    dedup_key: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    priority: Mapped[str | None] = mapped_column(String(16), nullable=True)  # HIGH / MEDIUM / LOW
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # --- Wave D: reaction feedback loop ---
    # reaction_count: total number of any emoji reactions received on this alert.
    # dismiss_count:  number of deliberate "ignored" / "dismissed" reactions.
    #                 When dismiss_count >= DISMISS_ESCALATION_THRESHOLD (3),
    #                 AlertService.record_reaction() doubles effective_cooldown_hours.
    # effective_cooldown_hours: per-alert cooldown override (hours).
    #   None  → use _REACTIVATE_COOLDOWN_HOURS default for the condition type.
    #   Set   → reactivate_cooled_down() uses this value instead of the default.
    #   Capped at MAX_EFFECTIVE_COOLDOWN_HOURS (48h) by record_reaction().
    reaction_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    dismiss_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    effective_cooldown_hours: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )

    watchlist_item: Mapped[WatchlistItem | None] = relationship(back_populates="alerts")

    def __repr__(self) -> str:
        return (
            f"<Alert ticker={self.ticker} "
            f"condition={self.condition_type} threshold={self.threshold} "
            f"status={self.status}>"
        )

    def is_triggered_by(
        self,
        current_price: float,
        change_pct: float,
        volume_ratio: float,
    ) -> bool:
        """Check if this alert should fire. Does NOT mutate state.

        THESIS_TRIGGER alerts are narrative watch rules — they are never
        triggered automatically by price/volume data. They must be
        dismissed or reactivated manually by the investor.
        """
        if self.status != AlertStatus.ACTIVE:
            return False
        match self.condition_type:
            case AlertConditionType.PRICE_ABOVE:
                return current_price >= self.threshold
            case AlertConditionType.PRICE_BELOW:
                return current_price <= self.threshold
            case AlertConditionType.CHANGE_PCT_UP:
                return change_pct >= self.threshold
            case AlertConditionType.CHANGE_PCT_DOWN:
                return change_pct <= -self.threshold
            case AlertConditionType.VOLUME_SPIKE:
                return volume_ratio >= self.threshold
            case AlertConditionType.THESIS_TRIGGER:
                return False  # narrative-only; never auto-triggered
            case _:
                return False

    def mark_triggered(self, price: float | None = None) -> None:
        """Transition alert to TRIGGERED state.

        Idempotent if already TRIGGERED or DISMISSED.
        """
        if self.status != AlertStatus.ACTIVE:
            return
        self.triggered_at = datetime.now(tz=UTC)
        if price is not None:
            self.triggered_price = price
        self.status = AlertStatus.TRIGGERED


# ---------------------------------------------------------------------------
# Reminder
# ---------------------------------------------------------------------------


class Reminder(Base):
    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # D-06: one reminder per watchlist item (the ORM maps it 1:1); unique index in 0013.
    watchlist_item_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("watchlist_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        unique=True,
    )
    frequency: Mapped[ReminderFrequency] = mapped_column(
        SAEnum(
            ReminderFrequency,
            name="reminderfrequency",
            create_constraint=False,
            values_callable=_values,
        ),
        nullable=False,
        default=ReminderFrequency.ON_SIGNAL,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    watchlist_item: Mapped[WatchlistItem] = relationship(back_populates="reminder")

    def __repr__(self) -> str:
        return f"<Reminder freq={self.frequency} enabled={self.enabled}>"


# ---------------------------------------------------------------------------
# WatchlistScan
# ---------------------------------------------------------------------------


class WatchlistScan(Base):
    """Snapshot of a watchlist scan — persisted by ScanService._persist_snapshot().

    Owner: watchlist segment.
    Used by: readmodel/dashboard for displaying scan history.
    """

    __tablename__ = "watchlist_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<WatchlistScan user={self.user_id} at={self.scanned_at}>"


# ---------------------------------------------------------------------------
# SignalEvent  (Wave 3 — Event Bus persistence)
# ---------------------------------------------------------------------------


class SignalEvent(Base):
    """Persisted record of an actionable signal detected by ScanService.

    Owner: watchlist segment.
    Written by: ScanService (via WatchlistRepository or direct session).
    Read by:    ProactiveAlertAgent (dedup), readmodel/dashboard (history).

    Boundary rule: ProactiveAlertAgent must NOT import this model directly —
    it reads signal history through WatchlistRepository.recent_signals().
    """

    __tablename__ = "signal_events"
    __table_args__ = (
        # Covers: WHERE user_id = ? AND occurred_at >= ? GROUP BY ticker
        # (get_recent_signals — the primary dashboard read path)
        Index("ix_signal_events_user_occurred", "user_id", "occurred_at"),
        # Covers: WHERE user_id = ? AND ticker = ? for per-ticker drill-down
        Index("ix_signal_events_user_ticker_occurred", "user_id", "ticker", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    ticker: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    signal_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    strength: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="technical")
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<SignalEvent ticker={self.ticker} type={self.signal_type} "
            f"strength={self.strength:.2f} processed={'yes' if self.processed_at else 'no'}>"
        )
