"""Discord tasks.loop wrapper for the thesis snapshot job (15:10 ICT = 08:10 UTC).

Owner: market segment (scheduling shim only).

Boundary fix B6: the job logic (``run_snapshot_job``) lives in
``src.thesis.snapshot_job`` because it writes ThesisSnapshot. This scheduler is
generic: it receives ``job: Callable[[], Awaitable[int]]`` wired by bootstrap and
does not import thesis.

S-14: both the daily loop and the manual trigger run through the platform job
runner. The daily run is JobSpec ``thesis.snapshot`` (VN trading days only, once per
ICT day via the ``job_runs`` ledger, catch-up on restart until 18:00, never raises,
failures reach the scheduler monitor). Rows are upserted per (thesis, ICT day), so a
manual re-run on the same day refreshes the row instead of duplicating it.
"""

from __future__ import annotations

import datetime
from collections.abc import Awaitable, Callable

from src.market.trading_calendar import VNTradingCalendar
from src.platform.logging import get_logger
from src.platform.scheduler_monitor import get_monitor
from src.platform.scheduling import JobSpec, catch_up, run_job, set_trading_calendar

logger = get_logger(__name__)

JOB_THESIS_SNAPSHOT = JobSpec(
    "thesis.snapshot",
    slot_ict=datetime.time(15, 10),
    catchup_until_ict=datetime.time(18, 0),
)
# Owner's /run_snapshot: any day, not in the daily ledger (the upsert keeps it
# idempotent per thesis per day).
JOB_THESIS_SNAPSHOT_MANUAL = JobSpec(
    "thesis.snapshot.manual", calendar="always", once_per_day=False
)


class SnapshotJobFailed(RuntimeError):
    """The manual snapshot run failed; details are in the job log."""


class SnapshotScheduler:
    """Thin Discord shim wrapping a job callable in a tasks.loop.

    Usage in bootstrap:
        scheduler = SnapshotScheduler(job=lambda: run_snapshot_job(quote_service, AsyncSessionLocal))
    """

    def __init__(self, job: Callable[[], Awaitable[int]]) -> None:
        from discord.ext import tasks

        self._job = job
        self._monitor = get_monitor()
        # Same injection the bot scheduler does; idempotent, and makes this job's
        # trading-day gate independent of import order.
        set_trading_calendar(VNTradingCalendar.is_trading_day)
        self._task = tasks.loop(time=datetime.time(8, 10, 0, tzinfo=datetime.UTC))(self._run)
        self._task.before_loop(self._before_loop)

    def start(self) -> None:
        if not self._task.is_running():
            self._monitor.register_task(JOB_THESIS_SNAPSHOT.name)
            self._task.start()
            logger.info("market.snapshot_scheduler.started", time_utc="08:10")

    def stop(self) -> None:
        self._task.cancel()
        logger.info("market.snapshot_scheduler.stopped")

    async def run_once(self) -> int:
        """Manual trigger: run the job now through the runner; returns rows written."""
        written: list[int] = []

        async def _body() -> None:
            written.append(await self._job())

        outcome = await run_job(JOB_THESIS_SNAPSHOT_MANUAL, _body)
        if outcome != "ok":
            raise SnapshotJobFailed("Chụp snapshot thất bại, xem log thesis.snapshot.manual.")
        return written[0] if written else 0

    async def _body(self) -> None:
        written = await self._job()
        await self._monitor.record_success(JOB_THESIS_SNAPSHOT.name)
        logger.info("market.snapshot_scheduler.done", written=written)

    async def _run(self) -> str:
        """Scheduled loop callback (never raises)."""
        return await run_job(JOB_THESIS_SNAPSHOT, self._body, monitor=self._monitor)

    async def _before_loop(self) -> None:
        await catch_up(JOB_THESIS_SNAPSHOT, self._run)
