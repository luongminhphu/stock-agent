"""S-23 / S-25: same-slot ordering and the scheduler job list."""

from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace

import pytest

import src.bot.scheduler as sched
from src.bot.scheduler import EodCloseCaptureScheduler
from src.platform.scheduling import JobSpec

ICT = dt.timezone(dt.timedelta(hours=7))
THURSDAY = dt.date(2026, 11, 12)  # trading day


class _Monitor:
    def __init__(self) -> None:
        self.ok: list[str] = []
        self.fail: list[str] = []

    def register_task(self, name: str) -> None: ...

    async def record_success(self, name: str) -> None:
        self.ok.append(name)

    async def record_failure(self, name: str, exc: Exception) -> None:
        self.fail.append(name)


def _capture(monkeypatch, *, pending: list[str], fail: bool = False) -> list[list[str]]:  # type: ignore[no-untyped-def]
    calls: list[list[str]] = []

    async def fake_capture(tickers: list[str]) -> SimpleNamespace:
        calls.append(tickers)
        if fail:
            raise RuntimeError("adapter down")
        return SimpleNamespace(pending=pending)

    monkeypatch.setattr("src.market.jobs.run_eod_close_capture", fake_capture)
    return calls


def _scheduler(monkeypatch, at: dt.time, fills: list[str]) -> EodCloseCaptureScheduler:  # type: ignore[no-untyped-def]
    async def fill() -> None:
        fills.append("fill")

    s = EodCloseCaptureScheduler(client=None, monitor=_Monitor(), after_close=[fill])  # type: ignore[arg-type]

    async def universe() -> list[str]:
        return ["HPG", "ACV"]

    monkeypatch.setattr(s, "_collect_universe", universe)
    monkeypatch.setattr(s, "_now_ict", lambda: dt.datetime.combine(THURSDAY, at, tzinfo=ICT))
    return s


def test_thesis_maintenance_runs_before_morning_brief() -> None:
    assert sched.JOB_THESIS_MAINTENANCE.slot_ict == dt.time(8, 25)
    assert sched.JOB_THESIS_MAINTENANCE.slot_ict < sched.JOB_BRIEF_MORNING.slot_ict
    assert dt.time(1, 25, tzinfo=dt.UTC) == sched._MAINTENANCE_TIME
    assert sched._MAINTENANCE_TIME < sched._MORNING_TIME


async def test_outcome_fill_waits_for_the_1505_capture(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    fills: list[str] = []
    calls = _capture(monkeypatch, pending=["ACV"])  # UPCoM not closed at 14:50
    s = _scheduler(monkeypatch, dt.time(14, 50), fills)
    await s._run("market.eod_close_capture")
    assert calls and fills == []

    # 15:05: the final capture succeeds → filler runs once, after it.
    _capture(monkeypatch, pending=[])
    monkeypatch.setattr(
        s, "_now_ict", lambda: dt.datetime.combine(THURSDAY, dt.time(15, 5), tzinfo=ICT)
    )
    await s._run("market.eod_close_capture")
    assert fills == ["fill"]


async def test_outcome_fill_runs_at_1505_even_if_1450_captured_everything(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    fills: list[str] = []
    calls = _capture(monkeypatch, pending=[])
    s = _scheduler(monkeypatch, dt.time(14, 50), fills)
    await s._run("market.eod_close_capture")
    assert fills == []
    monkeypatch.setattr(
        s, "_now_ict", lambda: dt.datetime.combine(THURSDAY, dt.time(15, 5), tzinfo=ICT)
    )
    await s._run("market.eod_close_capture")
    assert len(calls) == 1  # no second capture needed
    assert fills == ["fill"]


async def test_no_outcome_fill_when_the_capture_fails(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    fills: list[str] = []
    _capture(monkeypatch, pending=[], fail=True)
    s = _scheduler(monkeypatch, dt.time(15, 5), fills)
    await s._run("market.eod_close_capture")
    assert fills == []
    assert s._monitor.fail == ["market.eod_close_capture"]  # type: ignore[attr-defined]


def test_outcome_filler_has_no_clock_of_its_own() -> None:
    from discord.ext import tasks

    assert not isinstance(sched.OutcomeFillerScheduler._fill_task, tasks.Loop)
    assert sched.OutcomeFillerScheduler._fill_task.job_spec is sched.JOB_OUTCOME_FILL  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "spec", [v for v in vars(sched).values() if isinstance(v, JobSpec)], ids=lambda s: s.name
)
def test_docstring_lists_every_job(spec: JobSpec) -> None:
    doc = sched.__doc__ or ""
    assert f"[{spec.name}]" in doc
    assert not re.search(r"ThesisDrift|Watchdog", doc)
