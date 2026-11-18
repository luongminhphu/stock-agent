"""CorporateActionSyncScheduler: bot only owns the 17:30 ICT clock; job + guard live in market."""

from __future__ import annotations

import datetime as dt
from typing import Any
from unittest.mock import AsyncMock

import src.bot.scheduler as sched
from src.bot.scheduler import CorporateActionSyncScheduler
from src.market.jobs import JOB_CORPORATE_ACTIONS_SYNC


class _Monitor:
    def __init__(self) -> None:
        self.registered: list[str] = []
        self.ok: list[str] = []
        self.fail: list[str] = []

    def register_task(self, name: str) -> None:
        self.registered.append(name)

    async def record_success(self, name: str) -> None:
        self.ok.append(name)

    async def record_failure(self, name: str, exc: Exception) -> None:
        self.fail.append(name)


class _Job:
    def __init__(self, outcome: str = "ok") -> None:
        self.runs = 0
        self.outcome = outcome

    async def run(self) -> str:
        self.runs += 1
        return self.outcome


def test_clock_matches_the_market_jobspec() -> None:
    spec = JOB_CORPORATE_ACTIONS_SYNC
    assert spec.slot_ict == dt.time(17, 30) and spec.calendar == "trading_day"
    ict = dt.timezone(dt.timedelta(hours=7))
    slot = dt.datetime.combine(dt.date(2026, 11, 12), spec.slot_ict, tzinfo=ict)
    clock = sched._CORPORATE_ACTIONS_SYNC_TIME
    assert slot.astimezone(dt.UTC).timetz() == clock
    loop = CorporateActionSyncScheduler._task
    assert [t.replace(tzinfo=dt.UTC) for t in loop.time] == [clock]


def test_docstring_lists_the_job() -> None:
    assert f"[{JOB_CORPORATE_ACTIONS_SYNC.name}]" in (sched.__doc__ or "")


async def test_run_once_runs_the_guarded_job_and_records_success() -> None:
    monitor, job = _Monitor(), _Job()
    seen: list[Any] = []

    def factory(m: Any) -> _Job:
        seen.append(m)
        return job

    s = CorporateActionSyncScheduler(client=None, monitor=monitor, job_factory=factory)  # type: ignore[arg-type]
    assert await s.run_once() == "ok"
    assert await s.run_once() == "ok"
    assert job.runs == 2 and seen == [monitor]  # built once, with the scheduler's monitor
    assert monitor.ok == ["market.corporate_actions_sync"] * 2


async def test_skipped_or_failed_run_is_not_a_success() -> None:
    monitor = _Monitor()
    s = CorporateActionSyncScheduler(
        client=None,  # type: ignore[arg-type]
        monitor=monitor,
        job_factory=lambda _m: _Job("already_done"),
    )
    assert await s.run_once() == "already_done"
    assert monitor.ok == []


async def test_wiring_failure_never_raises() -> None:
    monitor = _Monitor()

    def broken(_m: Any) -> Any:
        raise RuntimeError("bootstrap not ready")

    s = CorporateActionSyncScheduler(client=None, monitor=monitor, job_factory=broken)  # type: ignore[arg-type]
    assert await s.run_once() == "failed"
    assert monitor.fail == ["market.corporate_actions_sync"]


async def test_before_loop_catches_up_with_the_market_spec(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[Any] = []

    async def fake_catch_up(spec: Any, run: Any) -> bool:
        calls.append(spec)
        await run()
        return True

    monkeypatch.setattr(sched, "catch_up", fake_catch_up)
    client = AsyncWithReady()
    job = _Job()
    s = CorporateActionSyncScheduler(client=client, monitor=_Monitor(), job_factory=lambda _m: job)  # type: ignore[arg-type]
    await s._before()
    assert calls == [JOB_CORPORATE_ACTIONS_SYNC] and job.runs == 1
    client.wait_until_ready.assert_awaited_once()


class AsyncWithReady:
    def __init__(self) -> None:
        self.wait_until_ready = AsyncMock()


def test_app_starts_the_scheduler(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import src.bot.app as app

    started: list[Any] = []
    monkeypatch.setattr(app, "_keep", lambda _bot, s: started.append(s) or s)
    app._start_corporate_action_sync_scheduler(object())  # type: ignore[arg-type]
    assert len(started) == 1 and isinstance(started[0], CorporateActionSyncScheduler)
