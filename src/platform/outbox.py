"""Transactional outbox for external side effects (plan §3.2, S-03).

Owner: platform segment (infrastructure only — no segment imports).

Why: the in-memory event bus is at-most-once and per process. A Discord message or a
paid AI call triggered from it is lost on restart, and an event published in the API
process never reaches the bot. Instead, the code that changes business state writes an
``outbox`` row **in the same transaction** (:func:`enqueue_outbox`); the bot process
delivers it later (:func:`run_outbox_once`).

Guarantees:

* **Atomic with the business write** — a rollback leaves no outbox row.
* **Idempotent enqueue** — ``UNIQUE(kind, dedup_key)``; a second enqueue with the same
  key is a no-op (``INSERT … ON CONFLICT DO NOTHING``).
* **At-least-once delivery** — one row per transaction: the row is locked with
  ``SELECT … FOR UPDATE SKIP LOCKED`` (PostgreSQL; SQLite has a single writer), the
  handler runs, then ``sent_at`` is set and committed. A crash between the handler and
  the commit re-delivers that one row, so handlers must tolerate a rare duplicate.
* **Retry with exponential backoff** — on failure ``attempts`` += 1, ``available_at`` is
  pushed back (30 s, 60 s, … capped at 1 h) and a short, redacted ``last_error`` is kept.
  After :data:`MAX_ATTEMPTS` the row is left in place (visible, never retried).
* A worker only claims kinds it has a handler for, so a kind whose handler is not wired
  in this process (e.g. channel not configured) stays pending instead of failing.

Handlers are registered by the segment that owns the side effect, at bootstrap/wiring
time, with :func:`register_outbox_handler`. A handler receives the JSON payload only.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.db import Base
from src.platform.logging import get_logger, redact_text

logger = get_logger(__name__)

OutboxHandler = Callable[[dict[str, Any]], Awaitable[None]]

MAX_ATTEMPTS = 8
BACKOFF_BASE_S = 30.0
BACKOFF_MAX_S = 3600.0
HANDLER_TIMEOUT_S = 60.0
DEFAULT_BATCH = 20
_ERROR_MAX = 300
KIND_MAX = 64
DEDUP_KEY_MAX = 200


class OutboxMessage(Base):
    """One pending (or delivered) external side effect."""

    __tablename__ = "outbox"
    __table_args__ = (
        UniqueConstraint("kind", "dedup_key", name="uq_outbox_kind_dedup_key"),
        Index("ix_outbox_due", "sent_at", "available_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(KIND_MAX), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(DEDUP_KEY_MAX), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)


# ── handler registry ─────────────────────────────────────────────────────────

_HANDLERS: dict[str, OutboxHandler] = {}


def register_outbox_handler(kind: str, handler: OutboxHandler) -> None:
    """Register the delivery function for ``kind`` in this process (last one wins)."""
    _HANDLERS[kind] = handler
    logger.info("outbox.handler_registered", kind=kind)


def outbox_handlers() -> dict[str, OutboxHandler]:
    return dict(_HANDLERS)


def reset_outbox_handlers() -> None:
    """Tests only."""
    _HANDLERS.clear()


# ── enqueue (caller's transaction) ───────────────────────────────────────────


def _utcnow() -> dt.datetime:
    return dt.datetime.now(tz=dt.UTC)


def _dialect(session: Any) -> str:
    bind = session.get_bind() if hasattr(session, "get_bind") else session.bind
    return str(bind.dialect.name)


async def enqueue_outbox(
    session: Any,
    kind: str,
    dedup_key: str,
    payload: Mapping[str, Any],
    *,
    delay: dt.timedelta | None = None,
) -> bool:
    """Write an outbox row inside ``session``'s current transaction (no commit).

    Returns True when a row was inserted, False when ``(kind, dedup_key)`` already
    exists (idempotent: the earlier row — sent or pending — wins). The payload must be
    JSON-serialisable and must not contain secrets.
    """
    if not kind or len(kind) > KIND_MAX:
        raise ValueError(f"outbox kind must be 1..{KIND_MAX} chars")
    if not dedup_key or len(dedup_key) > DEDUP_KEY_MAX:
        raise ValueError(f"outbox dedup_key must be 1..{DEDUP_KEY_MAX} chars")

    now = _utcnow()
    values = {
        "kind": kind,
        "dedup_key": dedup_key,
        "payload": dict(payload),
        "created_at": now,
        "available_at": now + (delay or dt.timedelta(0)),
        "attempts": 0,
    }
    dialect_insert: Callable[..., Any] = (
        pg_insert if _dialect(session) != "sqlite" else sqlite_insert
    )
    stmt = (
        dialect_insert(OutboxMessage)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["kind", "dedup_key"])
    )
    result: Any = await session.execute(stmt)
    inserted = bool(result.rowcount)
    logger.info("outbox.enqueued" if inserted else "outbox.duplicate", kind=kind)
    return inserted


# ── worker ───────────────────────────────────────────────────────────────────


def backoff_for(attempts: int) -> dt.timedelta:
    """Delay before the next try after ``attempts`` failures (1 → 30 s, 2 → 60 s, …)."""
    seconds = min(BACKOFF_BASE_S * (2 ** max(attempts - 1, 0)), BACKOFF_MAX_S)
    return dt.timedelta(seconds=seconds)


def _short_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    return redact_text(text)[:_ERROR_MAX]


async def run_outbox_once(
    session_factory: Callable[[], Any],
    handlers: Mapping[str, OutboxHandler],
    *,
    batch: int = DEFAULT_BATCH,
    handler_timeout_s: float = HANDLER_TIMEOUT_S,
) -> dict[str, int]:
    """Deliver up to ``batch`` due rows whose kind has a handler. Never raises.

    Each row is claimed, delivered and marked in its own transaction, so a slow or
    failing row never holds the others back and a crash re-delivers at most one row.
    """
    stats = {"sent": 0, "failed": 0, "gave_up": 0}
    kinds = sorted(handlers)
    if not kinds:
        return stats
    for _ in range(batch):
        try:
            outcome = await _deliver_one(session_factory, handlers, kinds, handler_timeout_s)
        except Exception as exc:  # noqa: BLE001 — DB down etc.: stop this round, retry later
            logger.error("outbox.round_failed", error=_short_error(exc))
            break
        if outcome is None:
            break
        stats[outcome] += 1
    if stats["sent"] or stats["failed"] or stats["gave_up"]:
        logger.info("outbox.round", **stats)
    return stats


async def _deliver_one(
    session_factory: Callable[[], Any],
    handlers: Mapping[str, OutboxHandler],
    kinds: list[str],
    handler_timeout_s: float,
) -> str | None:
    async with session_factory() as session:
        now = _utcnow()
        stmt = (
            select(OutboxMessage)
            .where(
                OutboxMessage.sent_at.is_(None),
                OutboxMessage.available_at <= now,
                OutboxMessage.attempts < MAX_ATTEMPTS,
                OutboxMessage.kind.in_(kinds),
            )
            .order_by(OutboxMessage.available_at, OutboxMessage.id)
            .limit(1)
        )
        if _dialect(session) == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)
        row = (await session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None

        log = logger.bind(outbox_id=row.id, kind=row.kind, attempt=row.attempts + 1)
        try:
            await asyncio.wait_for(handlers[row.kind](dict(row.payload)), handler_timeout_s)
        except Exception as exc:  # noqa: BLE001 — record, back off, keep the worker alive
            row.attempts += 1
            row.last_error = _short_error(exc)
            row.available_at = _utcnow() + backoff_for(row.attempts)
            gave_up = row.attempts >= MAX_ATTEMPTS
            await session.commit()
            if gave_up:
                log.error("outbox.gave_up", error=row.last_error)
                return "gave_up"
            log.warning("outbox.failed", error=row.last_error, retry_at=str(row.available_at))
            return "failed"

        row.attempts += 1
        row.sent_at = _utcnow()
        row.last_error = None
        await session.commit()
        log.info("outbox.sent")
        return "sent"
