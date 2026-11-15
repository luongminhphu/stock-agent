"""Shared job runner: calendar gate, once-per-day ledger, never raises, catch-up."""

from __future__ import annotations

import datetime as dt

import pytest

from src.platform import scheduling as sch
from src.platform.scheduler_monitor import SchedulerMonitor
from src.platform.scheduling import JobSpec, calendar_allows, run_job

MON, SAT, TET = dt.date(2026, 11, 16), dt.date(2026, 11, 14), dt.date(2026, 2, 17)


@pytest.fixture(autouse=True)
def calendar(monkeypatch):
    monkeypatch.setattr(sch, "_trading_day_fn", lambda d: d.weekday() < 5 and d != TET)


def test_calendar_gate():
    assert calendar_allows("trading_day", MON)
    assert not calendar_allows("trading_day", SAT)
    assert not calendar_allows("trading_day", TET)  # holidays skipped (S-15)
    assert calendar_allows("weekday", TET)
    assert calendar_allows("sunday", dt.date(2026, 11, 15))
    assert calendar_allows("monday", MON) and not calendar_allows("monday", TET)


async def test_once_per_day_runs_once():
    calls = []

    async def body():
        calls.append(1)

    spec = JobSpec("test.once")
    assert await run_job(spec, body, today=MON) == "ok"
    assert await run_job(spec, body, today=MON) == "already_done"
    assert await run_job(spec, body, today=MON + dt.timedelta(days=1)) == "ok"
    assert len(calls) == 2


async def test_failure_is_contained_and_retryable():
    monitor = SchedulerMonitor()
    monitor.register_task("test.fail")
    attempts = []

    async def boom():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("upstream down")

    spec = JobSpec("test.fail")
    assert await run_job(spec, boom, monitor=monitor, today=MON) == "failed"  # did not raise
    assert monitor.get_status()["test.fail"].consecutive_failures == 1
    assert await run_job(spec, boom, monitor=monitor, today=MON) == "ok"  # failed → may retry
    assert await sch.has_succeeded(spec, MON)


async def test_swallowed_failure_marks_ledger_failed():
    monitor = SchedulerMonitor()

    async def body_records_its_own_failure():
        await monitor.record_failure("test.swallow", RuntimeError("x"))

    spec = JobSpec("test.swallow")
    assert await run_job(spec, body_records_its_own_failure, monitor=monitor, today=MON) == "failed"
    assert not await sch.has_succeeded(spec, MON)


async def test_not_scheduled_on_holiday():
    async def body():
        raise AssertionError("must not run")

    assert await run_job(JobSpec("test.holiday"), body, today=TET) == "not_scheduled"


async def test_catch_up_window(monkeypatch):
    monkeypatch.setattr(sch, "_CATCHUP_DELAY_S", 0)
    ran = []

    async def run():
        ran.append(1)

    spec = JobSpec("test.catchup", slot_ict=dt.time(8, 30), catchup_until_ict=dt.time(10, 0))
    monkeypatch.setattr(sch, "now_ict", lambda: dt.datetime(2026, 11, 16, 8, 46, tzinfo=sch.ICT))
    assert await sch.catch_up(spec, run) is True
    monkeypatch.setattr(sch, "now_ict", lambda: dt.datetime(2026, 11, 16, 10, 30, tzinfo=sch.ICT))
    assert await sch.catch_up(spec, run) is False  # window passed
    assert ran == [1]
