"""Shared runner for scheduled jobs (Giai đoạn 2 — S-02/S-06/S-07/S-09/S-15).

Owner: platform segment. Jobs stay registered with ``discord.ext.tasks`` in the
bot adapter; every job body is wrapped by :func:`guarded`, which provides:

* **Calendar gate** — ``trading_day`` skips weekends *and* VN public holidays
  (previously only weekends, so AI briefs ran on Tết).
* **Run ledger** (``job_runs``, UNIQUE(job, run_date)) for once-per-day jobs:
  a restart or a manual re-run never repeats a job that already succeeded today,
  and a concurrent second process cannot claim the same run.
* **Catch-up** — :func:`catch_up` runs a missed once-per-day job on startup while
  still inside its catch-up window (bot restart at 08:46 no longer loses the
  morning brief).
* **Never raises** — an exception can no longer kill a ``tasks.loop`` forever.
* **Observability** — structlog contextvars ``job`` + ``run_id``; ``job.start`` /
  ``job.end`` with ``duration_ms`` and outcome; ledger keeps status and error.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import functools
import time
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Literal

import structlog
from sqlalchemy import Date, DateTime, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.db import AsyncSessionLocal, Base
from src.platform.logging import get_logger

logger = get_logger(__name__)

ICT = dt.timezone(dt.timedelta(hours=7))
Calendar = Literal["always", "weekday", "trading_day", "monday", "sunday"]
_STALE_RUNNING = dt.timedelta(minutes=30)
_CATCHUP_DELAY_S = 10.0


class JobRun(Base):
    """One row per (job, ICT date) for once-per-day jobs."""

    __tablename__ = "job_runs"
    __table_args__ = (UniqueConstraint("job", "run_date", name="uq_job_runs_job_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job: Mapped[str] = mapped_column(String(64), nullable=False)
    run_date: Mapped[dt.date] = mapped_column(Date, nullable=False)  # ICT trading date
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # running|ok|failed|skipped
    run_id: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


@dataclass(frozen=True)
class JobSpec:
    name: str
    calendar: Calendar = "trading_day"
    once_per_day: bool = True
    slot_ict: dt.time | None = None  # scheduled time; catch-up only after it
    catchup_until_ict: dt.time | None = None  # None = no catch-up


# platform must not import market (contract platform-independent): the adapter that
# registers jobs injects the VN trading calendar once at startup.
_trading_day_fn: Callable[[dt.date], bool] | None = None


def set_trading_calendar(fn: Callable[[dt.date], bool]) -> None:
    global _trading_day_fn
    _trading_day_fn = fn


def now_ict() -> dt.datetime:
    return dt.datetime.now(tz=ICT)


def calendar_allows(calendar: Calendar, day: dt.date) -> bool:
    if calendar == "always":
        return True
    if calendar == "sunday":
        return day.weekday() == 6
    if day.weekday() >= 5:
        return False
    if calendar == "weekday":
        return True
    if calendar == "monday":
        return day.weekday() == 0  # weekly reminders keep their Monday slot
    return _trading_day_fn(day) if _trading_day_fn else True


async def _claim(spec: JobSpec, day: dt.date, run_id: str) -> bool:
    """Insert/refresh the ledger row. False → someone already did (or is doing) it."""
    now = dt.datetime.now(tz=dt.UTC)
    async with AsyncSessionLocal() as s:
        row = (
            await s.execute(select(JobRun).where(JobRun.job == spec.name, JobRun.run_date == day))
        ).scalar_one_or_none()
        if row is not None:
            started = row.started_at
            if started.tzinfo is None:  # SQLite returns naive datetimes
                started = started.replace(tzinfo=dt.UTC)
            if row.status in ("ok", "skipped"):
                return False
            if row.status == "running" and now - started < _STALE_RUNNING:
                return False
            row.status, row.run_id, row.started_at = "running", run_id, now
            row.attempts += 1
            row.finished_at, row.error = None, None
        else:
            s.add(
                JobRun(
                    job=spec.name,
                    run_date=day,
                    status="running",
                    run_id=run_id,
                    attempts=1,
                    started_at=now,
                )
            )
        try:
            await s.commit()
        except IntegrityError:  # another process claimed it first
            await s.rollback()
            return False
    return True


async def _finish(spec: JobSpec, day: dt.date, run_id: str, status: str, error: str | None) -> None:
    async with AsyncSessionLocal() as s:
        row = (
            await s.execute(select(JobRun).where(JobRun.job == spec.name, JobRun.run_date == day))
        ).scalar_one_or_none()
        if row is not None and row.run_id == run_id:
            row.status, row.error = status, (error or None) and error[:500]
            row.finished_at = dt.datetime.now(tz=dt.UTC)
            await s.commit()


async def has_succeeded(spec: JobSpec, day: dt.date) -> bool:
    async with AsyncSessionLocal() as s:
        status = (
            await s.execute(
                select(JobRun.status).where(JobRun.job == spec.name, JobRun.run_date == day)
            )
        ).scalar_one_or_none()
    return status in ("ok", "skipped")


async def run_job(
    spec: JobSpec,
    body: Callable[[], Awaitable[Any]],
    *,
    monitor: Any | None = None,
    today: dt.date | None = None,
) -> str:
    """Run ``body`` under the guard. Returns the outcome; never raises."""
    day = today or now_ict().date()
    if not calendar_allows(spec.calendar, day):
        return "not_scheduled"

    run_id = uuid.uuid4().hex[:12]
    structlog.contextvars.bind_contextvars(job=spec.name, run_id=run_id)
    try:
        if spec.once_per_day:
            try:
                if not await _claim(spec, day, run_id):
                    logger.info("job.skip", reason="already_done_or_running")
                    return "already_done"
            except Exception as exc:  # ledger unavailable → still run, but say so
                logger.warning("job.ledger_unavailable", error_type=type(exc).__name__)

        started = time.monotonic()
        failures_before = _failure_count(monitor, spec.name)
        logger.info("job.start")
        outcome, error = "ok", None
        try:
            await body()
            if _failure_count(monitor, spec.name) > failures_before:
                outcome = "failed"  # the body recorded its own failure and swallowed it
        except Exception as exc:  # noqa: BLE001 — a job must never kill its loop
            outcome, error = "failed", f"{type(exc).__name__}: {exc}"
            logger.error("job.error", error_type=type(exc).__name__, exc_info=exc)
            if monitor is not None:
                try:
                    await monitor.record_failure(spec.name, exc)
                except Exception:  # noqa: BLE001
                    logger.warning("job.monitor_failed")
        logger.info(
            "job.end", outcome=outcome, duration_ms=round((time.monotonic() - started) * 1000)
        )
        if spec.once_per_day:
            try:
                await _finish(spec, day, run_id, outcome, error)
            except Exception as exc:  # noqa: BLE001
                logger.warning("job.ledger_finish_failed", error_type=type(exc).__name__)
        return outcome
    finally:
        structlog.contextvars.unbind_contextvars("job", "run_id")


def _failure_count(monitor: Any | None, name: str) -> int:
    if monitor is None:
        return 0
    try:
        status = monitor.get_status().get(name)
        return int(status.total_failures) if status else 0
    except Exception:  # noqa: BLE001
        return 0


AsyncFn = Callable[..., Coroutine[Any, Any, Any]]


def guarded(spec: JobSpec) -> Callable[[AsyncFn], AsyncFn]:
    """Decorator for bound task methods (``self`` must expose ``_monitor``).

    Returns a coroutine function so it stacks under ``discord.ext.tasks.loop``.
    """

    def deco(fn: AsyncFn) -> AsyncFn:
        @functools.wraps(fn)
        async def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            return await run_job(
                spec, lambda: fn(self, *args, **kwargs), monitor=getattr(self, "_monitor", None)
            )

        wrapper.job_spec = spec  # type: ignore[attr-defined]
        return wrapper

    return deco


async def catch_up(spec: JobSpec, run: Callable[[], Awaitable[Any]]) -> bool:
    """Run a missed once-per-day job if we are inside its catch-up window."""
    if not (spec.once_per_day and spec.slot_ict and spec.catchup_until_ict):
        return False
    now = now_ict()
    if not calendar_allows(spec.calendar, now.date()):
        return False
    if not (spec.slot_ict <= now.time().replace(tzinfo=None) < spec.catchup_until_ict):
        return False
    try:
        if await has_succeeded(spec, now.date()):
            return False
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "job.catchup_ledger_unavailable", job=spec.name, error_type=type(exc).__name__
        )
        return False
    logger.info("job.catchup", job=spec.name)
    # Let on_ready wiring (Discord client into delivery adapters) finish first.
    await asyncio.sleep(_CATCHUP_DELAY_S)
    await run()
    return True
