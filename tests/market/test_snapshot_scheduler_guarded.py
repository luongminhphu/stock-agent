"""S-14 — the thesis snapshot runs through the job runner: trading days, once per day."""

from __future__ import annotations

import datetime as dt
from unittest.mock import AsyncMock

import pytest

import src.platform.scheduling as scheduling
from src.market.snapshot_scheduler import SnapshotJobFailed, SnapshotScheduler

ICT = dt.timezone(dt.timedelta(hours=7))


@pytest.fixture(autouse=True)
def _restore_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    # SnapshotScheduler installs the VN calendar globally; restore after each test.
    monkeypatch.setattr(scheduling, "_trading_day_fn", scheduling._trading_day_fn)


async def test_skips_weekends_and_holidays(monkeypatch: pytest.MonkeyPatch) -> None:
    job = AsyncMock(return_value=3)
    sched = SnapshotScheduler(job=job)
    for day in (dt.date(2026, 11, 15), dt.date(2026, 9, 2)):  # Sunday, National Day
        monkeypatch.setattr(
            scheduling, "now_ict", lambda d=day: dt.datetime.combine(d, dt.time(15, 10), ICT)
        )
        assert await sched._run() == "not_scheduled"
    job.assert_not_awaited()


async def test_runs_once_per_trading_day(monkeypatch: pytest.MonkeyPatch) -> None:
    job = AsyncMock(return_value=3)
    sched = SnapshotScheduler(job=job)
    monkeypatch.setattr(
        scheduling, "now_ict", lambda: dt.datetime(2026, 11, 16, 15, 10, tzinfo=ICT)
    )
    assert await sched._run() == "ok"
    assert await sched._run() == "already_done"
    job.assert_awaited_once()


async def test_failure_is_recorded_and_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    job = AsyncMock(side_effect=[RuntimeError("quote down"), 2])
    sched = SnapshotScheduler(job=job)
    monkeypatch.setattr(
        scheduling, "now_ict", lambda: dt.datetime(2026, 11, 16, 15, 10, tzinfo=ICT)
    )
    assert await sched._run() == "failed"
    assert await sched._run() == "ok"  # failed day is not marked done


async def test_manual_run_goes_through_runner() -> None:
    sched = SnapshotScheduler(job=AsyncMock(return_value=4))
    assert await sched.run_once() == 4
    failing = SnapshotScheduler(job=AsyncMock(side_effect=RuntimeError("secret dsn")))
    with pytest.raises(SnapshotJobFailed) as err:
        await failing.run_once()
    assert "secret" not in str(err.value)
