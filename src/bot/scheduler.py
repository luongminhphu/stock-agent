"""Scheduler — orchestrate recurring bot tasks.

Owner: bot segment (adapter only).
No business logic and no DB access: each task calls its segment's ``jobs`` module
(briefing / thesis / watchlist / portfolio / market / ai.memory) and readmodel
queries, then delivers to Discord. This file keeps the ``tasks.loop`` times, the
JobSpecs (``@guarded``: calendar, job_runs ledger, catch-up), monitor bookkeeping
and embeds.

Registered tasks (ICT; JobSpec name in brackets):
    PortfolioSnapshotScheduler._morning_task   — weekdays 08:15 [portfolio_snapshot.morning]
    InvestorProfileScheduler._snapshot_task    — weekdays 08:20 [investor_profile.snapshot]
    ThesisMaintenanceScheduler._maintenance_task — weekdays 08:25, before the brief [thesis.maintenance]
    ReminderScheduler._daily_task              — weekdays 08:00 [reminder.daily]
    ReminderScheduler._weekly_task             — Mondays 08:00 [reminder.weekly]
    BriefingScheduler._morning_task            — weekdays 08:30 [briefing.morning]
    BriefingScheduler._eod_task                — weekdays 15:00 [briefing.eod]
    WatchlistScanScheduler._scan_task          — every 15 min in session [watchlist.scan]
    ProactiveWatchScheduler._morning_task      — weekdays 09:15 [proactive_watch.morning]
    ProactiveWatchScheduler._midday_task       — weekdays 11:15 [proactive_watch.midday]
    ProactiveWatchScheduler._pre_atc_task      — weekdays 14:15 [proactive_watch.pre_atc]
    EodCloseCaptureScheduler._task             — 14:50 + 15:05 [market.eod_close_capture]
    OutcomeFillerScheduler.run_after_close     — chained after the 15:05 close capture
                                                 succeeds, no clock of its own [decision.outcome_fill]
    DecisionReplayScheduler._replay_task       — weekdays 15:15 [decision.replay]
    /run_replay_scheduler (manual trigger)     — on demand via run_job [decision.replay.manual]
    EodPortfolioSnapshotScheduler._eod_task    — weekdays 15:20 [portfolio.eod_snapshot]
    PlanCheckScheduler._task                   — weekdays 15:30 [plan.check]
    DerivSimScheduler._task                    — every 5 min in derivatives session [deriv.sim]
    MemoryConsolidatorScheduler._consolidate_task — Sundays 09:00 [memory.consolidate]
    OutboxWorker._task                         — every 20 s, every day (outbox delivery; no JobSpec)

Note:
    MORNING_CHANNEL_ID and EOD_CHANNEL_ID must be set in settings.
    SCHEDULER_USER_ID is the service account used for scheduled tasks.

Channel routing:
    Briefing, ThesisMaintenance, InvestorProfile, DecisionReplay → morning_channel_id
    Proactive alerts (WatchlistScan, Reminder, ProactiveWatch, PlanCheck, DerivSim)
                                                                 → alert_channel_id
        alert_channel_id = DISCORD_ALERT_CHANNEL_ID if set, else morning_channel_id
    OutcomeFillerScheduler persists only — no Discord message (silent data enrichment job).
    ProactiveWatchScheduler emits events only — Discord delivery via ProactiveWatchSubscriber.
    PortfolioSnapshotScheduler emits events only — no channel routing, no Discord message.
        portfolio.PortfolioSnapshotListener handles P&L build + PortfolioSnapshotReadyEvent.

Wave 8:
    BriefingScheduler no longer calls BriefingService directly.
    It emits BriefingRequestedEvent → BriefingListener (briefing segment)
    handles delivery. Bot is a thin timing adapter only.

Wave D (ProactiveWatch):
    ProactiveWatchScheduler emits ProactiveWatchRequestedEvent (3×/day)
    → watchlist.ProactiveWatchListener runs ScanService + AlertService
    → ProactiveWatchAlertFiredEvent × N
    → bot.ProactiveWatchSubscriber batches and sends Discord embed.

Portfolio Snapshot loop:
    PortfolioSnapshotScheduler emits PortfolioSnapshotRequestedEvent (08:15 ICT)
    → portfolio.PortfolioSnapshotListener calls PnlService.get_portfolio_pnl()
    → publishes PortfolioSnapshotReadyEvent (enriched: unrealized_pnl_pct, top_exposed_tickers)

Wave E (Thesis Score Sensitivity):
    WatchlistScanScheduler injects ThesisScoreQuery(session) into ScanService.
    Tickers with thesis health score < 50 (Weak/Critical) fire on 2% moves
    instead of the default 3% threshold — earlier signal when thesis is struggling.
"""

from __future__ import annotations

import datetime
from collections.abc import Awaitable, Callable
from typing import Any

import discord
from discord.ext import tasks

from src.bot.commands.decision_embeds import build_replay_embed
from src.bot.commands.reminder_embeds import build_reminder_embed
from src.bot.commands.thesis_embeds import (
    build_maintenance_embed,
)
from src.bot.commands.watchlist_embeds import build_scan_embed
from src.platform.config import settings
from src.platform.logging import get_logger
from src.platform.scheduler_monitor import SchedulerMonitor, get_monitor
from src.platform.scheduling import JobSpec, catch_up, guarded, set_trading_calendar

# NOTE: src.platform.bootstrap imports are intentionally lazy (inline inside each
# method that uses them) to break the circular import:
#   bootstrap → src.bot.<subscriber>
#   → bot/__init__.py → scheduler.py (module-level)
#   → bootstrap (mid-load) → ImportError
# All other domain-service imports in this file follow the same lazy pattern.

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Job specs — calendar gate, once-per-day ledger, catch-up window (platform.scheduling)
# ---------------------------------------------------------------------------


def _t(h: int, m: int) -> datetime.time:
    return datetime.time(h, m)


JOB_INVESTOR_PROFILE = JobSpec(
    "investor_profile.snapshot", slot_ict=_t(8, 20), catchup_until_ict=_t(10, 0)
)
JOB_BRIEF_MORNING = JobSpec("briefing.morning", slot_ict=_t(8, 30), catchup_until_ict=_t(10, 0))
JOB_BRIEF_EOD = JobSpec("briefing.eod", slot_ict=_t(15, 0), catchup_until_ict=_t(18, 0))
JOB_WATCHLIST_SCAN = JobSpec("watchlist.scan", once_per_day=False)
JOB_THESIS_MAINTENANCE = JobSpec(
    "thesis.maintenance", slot_ict=_t(8, 25), catchup_until_ict=_t(11, 0)
)
JOB_REMINDER_DAILY = JobSpec("reminder.daily", slot_ict=_t(8, 0), catchup_until_ict=_t(11, 0))
JOB_REMINDER_WEEKLY = JobSpec(
    "reminder.weekly", calendar="monday", slot_ict=_t(8, 0), catchup_until_ict=_t(11, 0)
)
JOB_OUTCOME_FILL = JobSpec("decision.outcome_fill", slot_ict=_t(15, 5), catchup_until_ict=_t(18, 0))
JOB_DECISION_REPLAY = JobSpec("decision.replay", slot_ict=_t(15, 15), catchup_until_ict=_t(20, 0))
# Owner's /run_replay_scheduler: same body through the runner (logs, run_id, never
# raises), any day, not in the once-per-day ledger. Exclusion with the cron run is
# per decision row (lesson_status claim, SKIP LOCKED), so both may overlap safely.
JOB_DECISION_REPLAY_MANUAL = JobSpec(
    "decision.replay.manual", calendar="always", once_per_day=False
)
JOB_MEMORY_CONSOLIDATE = JobSpec(
    "memory.consolidate", calendar="sunday", slot_ict=_t(9, 0), catchup_until_ict=_t(20, 0)
)
JOB_PROACTIVE_MORNING = JobSpec("proactive_watch.morning")
JOB_PROACTIVE_MIDDAY = JobSpec("proactive_watch.midday")
JOB_PROACTIVE_PRE_ATC = JobSpec("proactive_watch.pre_atc")
JOB_PORTFOLIO_SNAPSHOT = JobSpec("portfolio_snapshot.morning")
JOB_EOD_PORTFOLIO_SNAPSHOT = JobSpec("portfolio.eod_snapshot", once_per_day=False)
JOB_EOD_CLOSE_CAPTURE = JobSpec("market.eod_close_capture", once_per_day=False)
JOB_PLAN_CHECK = JobSpec("plan.check", once_per_day=False)
JOB_DERIV_SIM = JobSpec("deriv.sim", calendar="always", once_per_day=False)


def _install_trading_calendar() -> None:
    from src.market.trading_calendar import VNTradingCalendar  # noqa: PLC0415

    set_trading_calendar(VNTradingCalendar.is_trading_day)


_install_trading_calendar()

# ---------------------------------------------------------------------------
# Market-hours gate for intraday loops (WatchlistScanScheduler)
# ---------------------------------------------------------------------------


def _in_market_hours(now_utc: datetime.datetime) -> bool:
    """Return True if now_utc falls within Vietnamese tradable market hours.

    Wave 4: delegates to VNTradingCalendar so the watchlist scan skips
    the 11:30–13:00 lunch break and public holidays — previously they polled
    every 15/60 min into a closed session.
    """
    from src.market.trading_calendar import VNTradingCalendar  # noqa: PLC0415

    if now_utc.weekday() >= 5:
        return False
    # Calendar works in ICT; convert the UTC tick first.
    now_ict = now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=7)))
    return VNTradingCalendar.is_trading_now(now_ict)


# ---------------------------------------------------------------------------
# InvestorProfileScheduler
# ---------------------------------------------------------------------------

_INVESTOR_PROFILE_TIME = datetime.time(hour=1, minute=20, tzinfo=datetime.UTC)  # 08:20 ICT


class InvestorProfileScheduler:
    """Build daily InvestorProfileSnapshot at 08:20 ICT (weekdays).

    Runs 10 min before ThesisMaintenanceScheduler (08:30) and
    10 min before BriefingScheduler (08:30) so the morning brief
    always has fresh behavioral patterns, win_rate, and lessons.

    Flow (ai.memory.jobs.build_investor_profile_snapshot):
        1. get_investor_profile_service() — retrieve (class, user_id) from bootstrap.
        2. InvestorProfileService.build_snapshot(user_id) — pure data aggregation, no AI.
        3. session.commit() — persist snapshot.
        4. Log result; record success/failure in SchedulerMonitor.

    Graceful skip:
        - If get_investor_profile_service() returns None (scheduler_user_id not set).
        - All exceptions are caught and recorded; never blocks downstream schedulers.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("investor_profile.snapshot")
        self._snapshot_task.start()
        logger.info("scheduler.investor_profile.started", time_ict="08:20")

    def stop(self) -> None:
        self._snapshot_task.cancel()
        logger.info("scheduler.investor_profile.stopped")

    @tasks.loop(time=_INVESTOR_PROFILE_TIME)
    @guarded(JOB_INVESTOR_PROFILE)
    async def _snapshot_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return

        task_name = "investor_profile.snapshot"

        from src.ai.memory.jobs import build_investor_profile_snapshot

        try:
            if not await build_investor_profile_snapshot():
                return  # not configured — skipped (logged by the job)
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.investor_profile.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)

    @_snapshot_task.before_loop
    async def _before_snapshot(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_INVESTOR_PROFILE, self._snapshot_task)


# ---------------------------------------------------------------------------
# BriefingScheduler
# ---------------------------------------------------------------------------

_MORNING_TIME = datetime.time(hour=1, minute=30, tzinfo=datetime.UTC)  # 08:30 ICT
_EOD_TIME = datetime.time(hour=8, minute=0, tzinfo=datetime.UTC)  # 15:00 ICT


class BriefingScheduler:
    """Emit BriefingRequestedEvent on schedule. Attach to a discord.Client after login.

    Wave 8: scheduler is now a thin timing adapter only.
    All briefing domain logic (BriefingService, Discord delivery) lives in
    BriefingListener (briefing segment). Bot emits the event; briefing handles the rest.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("briefing.morning")
        self._monitor.register_task("briefing.eod")
        self._morning_task.start()
        self._eod_task.start()
        logger.info("scheduler.briefing.started")

    def stop(self) -> None:
        self._morning_task.cancel()
        self._eod_task.cancel()
        logger.info("scheduler.briefing.stopped")

    @tasks.loop(time=_MORNING_TIME)
    @guarded(JOB_BRIEF_MORNING)
    async def _morning_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit_brief(phase="morning")

    @_morning_task.before_loop
    async def _before_morning(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_BRIEF_MORNING, self._morning_task)

    @tasks.loop(time=_EOD_TIME)
    @guarded(JOB_BRIEF_EOD)
    async def _eod_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit_brief(phase="eod")

    @_eod_task.before_loop
    async def _before_eod(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_BRIEF_EOD, self._eod_task)

    async def _emit_brief(self, phase: str) -> None:
        """Run the brief use-case (briefing segment); failures propagate to the job runner."""
        from src.briefing.jobs import run_scheduled_brief

        if not getattr(settings, "scheduler_user_id", None):
            logger.warning("scheduler.briefing.skipped", phase=phase, reason="no scheduler_user_id")
            return
        await run_scheduled_brief(phase)
        await self._monitor.record_success(f"briefing.{phase}")


# ---------------------------------------------------------------------------
# WatchlistScanScheduler
# ---------------------------------------------------------------------------

# 15 phút: danh mục/watchlist nắm giữ trung hạn — quét dày hơn chỉ tăng tải API của CTCK
_SCAN_INTERVAL_MINUTES = 15


class WatchlistScanScheduler:
    """Scan watchlist every 15 minutes during market hours and notify Discord.

    - Runs weekdays 09:00–15:00 ICT only (silent outside market hours).
    - Step 0: reactivate_cooled_down() — re-arm auto_reactivate alerts past
      their cooldown window (isolated session, non-blocking).
    - Sends embed only when signals exist (alert_triggered or strong_move).
    - ON_SIGNAL reminders piggyback on the same embed — no extra message.
    - Does NOT call AI — zero token cost.
    - Channel: settings.alert_channel_id (DISCORD_ALERT_CHANNEL_ID → morning_channel_id).

    Wave 2 enrichment:
    - TickerDirectionQuery injected into ScanService to enable THESIS_DIVERGENCE signals.
      Created per-tick with the same session as ScanService (session-scoped, not singleton).

    Wave E enrichment:
    - ThesisScoreQuery injected into ScanService to lower the strong_move threshold
      from 3% → 2% for tickers whose thesis health score is Weak/Critical (< 50).
      Created per-tick alongside TickerDirectionQuery — same session, zero extra cost.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("watchlist.scan")
        self._scan_task.start()
        logger.info("scheduler.scan.started", interval_minutes=_SCAN_INTERVAL_MINUTES)

    def stop(self) -> None:
        self._scan_task.cancel()
        logger.info("scheduler.scan.stopped")

    @tasks.loop(minutes=_SCAN_INTERVAL_MINUTES)
    @guarded(JOB_WATCHLIST_SCAN)
    async def _scan_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if not _in_market_hours(now_utc):
            return

        task_name = "watchlist.scan"
        user_id = getattr(settings, "scheduler_user_id", None)
        channel_id = settings.alert_channel_id or None
        if not user_id or not channel_id:
            logger.warning(
                "scheduler.scan.skipped",
                reason="scheduler_user_id or alert_channel_id not configured",
            )
            return

        from src.watchlist.jobs import reactivate_cooled_down_alerts, scan_watchlist

        # ── Step 0: Reactivate cooled-down alerts (isolated commit, never raises) ───────────────────────
        await reactivate_cooled_down_alerts(
            str(user_id), cooldown_hours=settings.alert_reactivate_cooldown_hours
        )

        # ── Step 1: Scan ─────────────────────────────────────────────────────────────────────────────────
        try:
            result = await scan_watchlist(str(user_id))

            if not result.signals and not result.on_signal_reminders:
                await self._monitor.record_success(task_name)
                return

            channel = self._client.get_channel(int(channel_id))
            if channel is None:
                logger.warning("scheduler.scan.channel_not_found", channel_id=channel_id)
                await self._monitor.record_failure(
                    task_name, RuntimeError(f"channel {channel_id} not found")
                )
                return

            # Wave 4b: digest top-N signals (settings.scan_alert_digest_top_n)
            embed = build_scan_embed(result, now_utc, top_n=settings.scan_alert_digest_top_n)
            await channel.send(embed=embed)  # type: ignore[union-attr]
            logger.info(
                "scheduler.scan.notified",
                signals=len(result.signals),
                triggered=result.triggered_count,
                on_signal_reminders=len(result.on_signal_reminders),
            )
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.scan.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)

    @_scan_task.before_loop
    async def _before_scan(self) -> None:
        await self._client.wait_until_ready()


# ---------------------------------------------------------------------------
# ThesisMaintenanceScheduler
# ---------------------------------------------------------------------------

# 08:25 ICT: five minutes before the morning brief (08:30) so the brief reads fresh
# catalyst / assumption state (S-23).
_MAINTENANCE_TIME = datetime.time(hour=1, minute=25, tzinfo=datetime.UTC)  # 08:25 ICT
_MAINTENANCE_STALE_DAYS = 3
_CATALYST_LOOKAHEAD_DAYS = 30  # fetch catalysts within this window


class ThesisMaintenanceScheduler:
    """Runs at 08:25 ICT on trading days, before the 08:30 morning brief.

    Flow:
        1.  auto_expire_overdue_catalysts()  — không tốn token, chạy đầu tiên.
                                               Fail → log + record_failure, tiếp tục (non-blocking).
        1b. get_upcoming_catalysts()         — lấy catalyst sắp đến trong 30 ngày.
                                               Isolated session, non-blocking.
                                               Chạy độc lập với Step 1 — Step 1 fail không ngăn Step 1b.
        2.  Discord notify nếu có thay đổi hoặc có upcoming catalysts chưa notified hôm nay.

    Tất cả các bước dùng session riêng biệt — expire, upcoming query và review độc lập nhau.
    Bước nào fail chỉ ảnh hưởng đến output của chính nó, không rollback bước khác.

    Deduplication (in-memory, no DB migration):
        _notified_catalyst_ids — set[int] of catalyst IDs already notified today.
        _last_dedup_date       — resets the set when the calendar date changes.
        Upcoming catalysts are filtered to new-only before building the embed.
        IDs are added to the set only after a successful Discord send.
        The set resets naturally on process restart (daily cron runs once/day).
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()
        # Dedup state — in-memory, resets on new calendar day or process restart
        self._notified_catalyst_ids: set[int] = set()
        self._last_dedup_date: datetime.date | None = None

    def _reset_dedup_if_new_day(self, today: datetime.date) -> None:
        """Reset the notified-IDs set when the calendar date has changed."""
        if self._last_dedup_date != today:
            if self._notified_catalyst_ids:
                logger.info(
                    "scheduler.thesis_maintenance.dedup_reset",
                    previous_date=str(self._last_dedup_date),
                    cleared_ids=len(self._notified_catalyst_ids),
                )
            self._notified_catalyst_ids = set()
            self._last_dedup_date = today

    def start(self) -> None:
        self._monitor.register_task("thesis.maintenance")
        self._maintenance_task.start()
        logger.info("scheduler.thesis_maintenance.started")

    def stop(self) -> None:
        self._maintenance_task.cancel()
        logger.info("scheduler.thesis_maintenance.stopped")

    @tasks.loop(time=_MAINTENANCE_TIME)
    @guarded(JOB_THESIS_MAINTENANCE)
    async def _maintenance_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return

        task_name = "thesis.maintenance"
        user_id = getattr(settings, "scheduler_user_id", None)
        channel_id = getattr(settings, "morning_channel_id", None)
        if not user_id:
            logger.warning(
                "scheduler.thesis_maintenance.skipped",
                reason="scheduler_user_id not configured",
            )
            return

        today = now_utc.date()
        self._reset_dedup_if_new_day(today)

        expired_count = 0
        reviews: list[Any] = []
        upcoming_catalysts: list[dict[str, Any]] = []

        # -- Step 1: Auto-expire overdue catalysts (no AI, no token cost) --
        try:
            from src.thesis.jobs import expire_overdue_catalysts

            expired_count = await expire_overdue_catalysts(str(user_id))
        except Exception as exc:
            logger.error("scheduler.thesis_maintenance.expire_error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)

        # -- Step 1b: Fetch upcoming catalysts (no AI, isolated session, non-blocking) --
        try:
            from src.readmodel.thesis_query_service import fetch_upcoming_catalysts

            all_upcoming = await fetch_upcoming_catalysts(
                str(user_id), days=_CATALYST_LOOKAHEAD_DAYS
            )

            new_upcoming = [
                c for c in all_upcoming if c.get("id") not in self._notified_catalyst_ids
            ]

            logger.info(
                "scheduler.thesis_maintenance.upcoming_catalysts_fetched",
                total=len(all_upcoming),
                new=len(new_upcoming),
                already_notified=len(all_upcoming) - len(new_upcoming),
            )
            upcoming_catalysts = new_upcoming
        except Exception as exc:
            logger.warning(
                "scheduler.thesis_maintenance.upcoming_catalysts_error",
                error=str(exc),
            )
            upcoming_catalysts = []

        await self._monitor.record_success(task_name)

        has_content = expired_count > 0 or reviews or upcoming_catalysts
        if not has_content:
            return

        if not channel_id:
            logger.warning(
                "scheduler.thesis_maintenance.notify_skipped",
                reason="morning_channel_id not configured",
                expired_count=expired_count,
                review_count=len(reviews),
                upcoming_count=len(upcoming_catalysts),
            )
            return

        channel = self._client.get_channel(int(channel_id))
        if channel is None:
            logger.warning(
                "scheduler.thesis_maintenance.channel_not_found",
                channel_id=channel_id,
            )
            return

        try:
            embed = build_maintenance_embed(
                expired_count=expired_count,
                reviews=reviews,
                now_utc=now_utc,
                upcoming_catalysts=upcoming_catalysts if upcoming_catalysts else None,
            )
            await channel.send(embed=embed)  # type: ignore[union-attr]

            newly_notified_ids = {c["id"] for c in upcoming_catalysts if c.get("id") is not None}
            self._notified_catalyst_ids.update(newly_notified_ids)

            logger.info(
                "scheduler.thesis_maintenance.notified",
                upcoming_catalyst_count=len(upcoming_catalysts),
                dedup_set_size=len(self._notified_catalyst_ids),
            )
        except Exception as exc:
            logger.error("scheduler.thesis_maintenance.notify_error", error=str(exc))

    @_maintenance_task.before_loop
    async def _before_maintenance(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_THESIS_MAINTENANCE, self._maintenance_task)


# ---------------------------------------------------------------------------
# ReminderScheduler
# ---------------------------------------------------------------------------

_REMINDER_DAILY_TIME = datetime.time(hour=1, minute=0, tzinfo=datetime.UTC)  # 08:00 ICT
_REMINDER_WEEKLY_TIME = datetime.time(hour=1, minute=0, tzinfo=datetime.UTC)  # 08:00 ICT Mon


class ReminderScheduler:
    """Send scheduled reminders to Discord at 08:00 ICT.

    - daily_task  — runs every weekday, sends DAILY reminders due today.
    - weekly_task — runs every Monday, sends WEEKLY reminders due this week.

    Channel: settings.alert_channel_id.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("reminder.daily")
        self._monitor.register_task("reminder.weekly")
        self._daily_task.start()
        self._weekly_task.start()
        logger.info("scheduler.reminder.started")

    def stop(self) -> None:
        self._daily_task.cancel()
        self._weekly_task.cancel()
        logger.info("scheduler.reminder.stopped")

    @tasks.loop(time=_REMINDER_DAILY_TIME)
    @guarded(JOB_REMINDER_DAILY)
    async def _daily_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return
        await self._run_reminders(frequency="daily", task_name="reminder.daily")

    @_daily_task.before_loop
    async def _before_daily(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_REMINDER_DAILY, self._daily_task)

    @tasks.loop(time=_REMINDER_WEEKLY_TIME)
    @guarded(JOB_REMINDER_WEEKLY)
    async def _weekly_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() != 0:  # Monday only
            return
        await self._run_reminders(frequency="weekly", task_name="reminder.weekly")

    @_weekly_task.before_loop
    async def _before_weekly(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_REMINDER_WEEKLY, self._weekly_task)

    async def _run_reminders(self, frequency: str, task_name: str) -> None:
        user_id = getattr(settings, "scheduler_user_id", None)
        channel_id = settings.alert_channel_id or None
        if not user_id or not channel_id:
            logger.warning(
                "scheduler.reminder.skipped",
                frequency=frequency,
                reason="scheduler_user_id or alert_channel_id not configured",
            )
            return

        def open_sender() -> Callable[[str], Awaitable[None]] | None:
            channel = self._client.get_channel(int(channel_id))
            if channel is None:
                logger.warning("scheduler.reminder.channel_not_found", channel_id=channel_id)
                return None

            ict_time = datetime.datetime.now(
                tz=datetime.timezone(datetime.timedelta(hours=7))
            ).strftime("%d/%m/%Y %H:%M")
            freq_label = "hàng ngày" if frequency == "daily" else "hàng tuần"

            async def send(ticker: str) -> None:
                embed = build_reminder_embed(ticker, freq_label, ict_time)
                await channel.send(embed=embed)  # type: ignore[union-attr]

            return send

        try:
            from src.watchlist.jobs import deliver_due_reminders

            sent = await deliver_due_reminders(str(user_id), frequency, open_sender)
            if sent is None:
                await self._monitor.record_failure(
                    task_name, RuntimeError(f"channel {channel_id} not found")
                )
                return
            if not sent:
                await self._monitor.record_success(task_name)
                return

            logger.info(
                "scheduler.reminder.notified",
                frequency=frequency,
                count=sent,
            )
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.reminder.error", frequency=frequency, error=str(exc))
            await self._monitor.record_failure(task_name, exc)


# ---------------------------------------------------------------------------
# OutcomeFillerScheduler
# ---------------------------------------------------------------------------


class OutcomeFillerScheduler:
    """Fill DecisionLog outcome fields once per trading day, after the close capture.

    S-23: this job has no clock of its own. EodCloseCaptureScheduler calls
    ``run_after_close`` once its 15:05 ICT capture (or a later catch-up) has
    succeeded, so outcome prices are the official close and never the last
    intraday tick. The ``decision.outcome_fill`` ledger row keeps it to one run
    per day even though the capture may call it more than once. It still runs
    before DecisionReplayScheduler (15:15) so replay reads fresh outcomes.

    Bot is a thin timing adapter only. All business logic lives in
    thesis.jobs.fill_decision_outcomes (OutcomeFillerService). No Discord message
    is sent (silent job).

    Flow:
        1. OutcomeFillerService.fill_pending_outcomes(user_id)
           — find DecisionLogs past review_horizon_days with null outcome_pnl_pct
           — fetch quote.price from QuoteService
           — compute pnl_pct, classify OutcomeVerdict, persist
        2. session.commit()
        3. Log filled_count; record success/failure in SchedulerMonitor.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("decision.outcome_fill")
        logger.info("scheduler.outcome_filler.started", trigger="after market.eod_close_capture")

    def stop(self) -> None:
        logger.info("scheduler.outcome_filler.stopped")

    async def run_after_close(self) -> None:
        """Entry point for EodCloseCaptureScheduler; guarded, never raises."""
        await self._fill_task()

    @guarded(JOB_OUTCOME_FILL)
    async def _fill_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return

        task_name = "decision.outcome_fill"
        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            logger.warning(
                "scheduler.outcome_filler.skipped",
                reason="scheduler_user_id not configured",
            )
            return

        try:
            from src.thesis.jobs import fill_decision_outcomes

            await fill_decision_outcomes(str(user_id))
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.outcome_filler.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)


# ---------------------------------------------------------------------------
# DecisionReplayScheduler
# ---------------------------------------------------------------------------

_REPLAY_TIME = datetime.time(hour=8, minute=15, tzinfo=datetime.UTC)  # 15:15 ICT


class DecisionReplayScheduler:
    """Run daily decision replay at 15:15 ICT (after market close).

    Replays recent open/close decisions, compares against outcomes,
    extracts behavioral patterns for InvestorProfile learning.

    Channel: settings.morning_channel_id.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("decision.replay")
        self._replay_task.start()
        logger.info("scheduler.decision_replay.started")

    def stop(self) -> None:
        self._replay_task.cancel()
        logger.info("scheduler.decision_replay.stopped")

    @tasks.loop(time=_REPLAY_TIME)
    @guarded(JOB_DECISION_REPLAY)
    async def _replay_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return

        task_name = "decision.replay"
        user_id = getattr(settings, "scheduler_user_id", None)
        channel_id = getattr(settings, "morning_channel_id", None)
        if not user_id:
            logger.warning(
                "scheduler.decision_replay.skipped",
                reason="scheduler_user_id not configured",
            )
            return

        try:
            from src.thesis.jobs import run_decision_replay

            replay_result = await run_decision_replay()

            if not replay_result:
                await self._monitor.record_success(task_name)
                return

            if not channel_id:
                logger.warning(
                    "scheduler.decision_replay.notify_skipped",
                    reason="morning_channel_id not configured",
                )
                await self._monitor.record_success(task_name)
                return

            channel = self._client.get_channel(int(channel_id))
            if channel is None:
                logger.warning(
                    "scheduler.decision_replay.channel_not_found",
                    channel_id=channel_id,
                )
                await self._monitor.record_failure(
                    task_name, RuntimeError(f"channel {channel_id} not found")
                )
                return

            embed = build_replay_embed(replay_result, now_utc)
            await channel.send(embed=embed)  # type: ignore[union-attr]
            logger.info("scheduler.decision_replay.notified")
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.decision_replay.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)

    @_replay_task.before_loop
    async def _before_replay(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_DECISION_REPLAY, self._replay_task)


# ---------------------------------------------------------------------------
# MemoryConsolidatorScheduler
# ---------------------------------------------------------------------------

_MEMORY_CONSOLIDATE_TIME = datetime.time(hour=2, minute=0, tzinfo=datetime.UTC)  # 09:00 ICT


class MemoryConsolidatorScheduler:
    """Run weekly memory distillation every Sunday at 09:00 ICT.

    Calls ai.memory.jobs.consolidate_memory() → MemoryConsolidator.run(session) to synthesise episodic
    AIInteractionLog rows from the past 7 days into a MemorySnapshot (semantic
    patterns: behavioral_patterns, cognitive_biases, strengths, blind_spots,
    confidence_calibration).

    Flow:
        1. get_memory_consolidator() — retrieve singleton from bootstrap.
           Returns None if scheduler_user_id is not configured → graceful skip.
        2. Open a session → call consolidator.run(session) (ai.memory.jobs).
           MemoryConsolidator handles its own commit; session is closed here.
        3. Log snapshot_id + episode_count from the returned MemorySnapshot.
           Returns None when episodes < 3 or AI/DB error — both are non-fatal.
        4. Record success/failure in SchedulerMonitor.

    Graceful skip:
        - If get_memory_consolidator() returns None (scheduler_user_id not set).
        - If consolidator.run() returns None (not enough episodes or AI error).
        - All exceptions are caught and recorded; never blocks other schedulers.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("memory.consolidate")
        self._consolidate_task.start()
        logger.info("scheduler.memory_consolidator.started", time_ict="Sunday 09:00")

    def stop(self) -> None:
        self._consolidate_task.cancel()
        logger.info("scheduler.memory_consolidator.stopped")

    @tasks.loop(time=_MEMORY_CONSOLIDATE_TIME)
    @guarded(JOB_MEMORY_CONSOLIDATE)
    async def _consolidate_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() != 6:
            return

        task_name = "memory.consolidate"

        from src.ai.memory.jobs import consolidate_memory

        try:
            if not await consolidate_memory():
                return  # not configured — skipped (logged by the job)
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error("scheduler.memory_consolidator.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)

    @_consolidate_task.before_loop
    async def _before_consolidate(self) -> None:
        await self._client.wait_until_ready()
        await catch_up(JOB_MEMORY_CONSOLIDATE, self._consolidate_task)


# ---------------------------------------------------------------------------
# ProactiveWatchScheduler
# ---------------------------------------------------------------------------

# ICT = UTC+7  →  subtract 7h for UTC
_PROACTIVE_MORNING_TIME = datetime.time(hour=2, minute=15, tzinfo=datetime.UTC)  # 09:15 ICT
_PROACTIVE_MIDDAY_TIME = datetime.time(hour=4, minute=15, tzinfo=datetime.UTC)  # 11:15 ICT
_PROACTIVE_PRE_ATC_TIME = datetime.time(hour=7, minute=15, tzinfo=datetime.UTC)  # 14:15 ICT


class ProactiveWatchScheduler:
    """Emit ProactiveWatchRequestedEvent 3× per trading day.

    Owner: bot segment — thin timing adapter only. No scan logic here.

    Phases:
        morning  — 09:15 ICT  after market open settles
        midday   — 11:15 ICT  mid-session check
        pre_atc  — 14:15 ICT  15 min before ATC

    Event chain:
        ProactiveWatchRequestedEvent  [bot → watchlist]
          → watchlist.ProactiveWatchListener
            → ScanService.scan_user()
            → AlertService.process_triggered()
            → ProactiveWatchAlertFiredEvent × N  [watchlist → bot]
              → ProactiveWatchSubscriber → Discord

    Graceful skip:
        - Weekends (weekday >= 5).
        - scheduler_user_id not configured → warning log, no event emitted.
        - All exceptions caught and recorded; never blocks other schedulers.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("proactive_watch.morning")
        self._monitor.register_task("proactive_watch.midday")
        self._monitor.register_task("proactive_watch.pre_atc")
        self._morning_task.start()
        self._midday_task.start()
        self._pre_atc_task.start()
        logger.info(
            "scheduler.proactive_watch.started",
            phases=["09:15", "11:15", "14:15"],
        )

    def stop(self) -> None:
        self._morning_task.cancel()
        self._midday_task.cancel()
        self._pre_atc_task.cancel()
        logger.info("scheduler.proactive_watch.stopped")

    # ── morning: 09:15 ICT ──────────────────────────────────────────────────────────────────────────────────────

    @tasks.loop(time=_PROACTIVE_MORNING_TIME)
    @guarded(JOB_PROACTIVE_MORNING)
    async def _morning_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit(phase="morning", task_name="proactive_watch.morning")

    @_morning_task.before_loop
    async def _before_morning(self) -> None:
        await self._client.wait_until_ready()

    # ── midday: 11:15 ICT ──────────────────────────────────────────────────────────────────────────────────────

    @tasks.loop(time=_PROACTIVE_MIDDAY_TIME)
    @guarded(JOB_PROACTIVE_MIDDAY)
    async def _midday_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit(phase="midday", task_name="proactive_watch.midday")

    @_midday_task.before_loop
    async def _before_midday(self) -> None:
        await self._client.wait_until_ready()

    # ── pre_atc: 14:15 ICT ────────────────────────────────────────────────────────────────────────────────────

    @tasks.loop(time=_PROACTIVE_PRE_ATC_TIME)
    @guarded(JOB_PROACTIVE_PRE_ATC)
    async def _pre_atc_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit(phase="pre_atc", task_name="proactive_watch.pre_atc")

    @_pre_atc_task.before_loop
    async def _before_pre_atc(self) -> None:
        await self._client.wait_until_ready()

    # ── shared emit ─────────────────────────────────────────────────────────────────────────────────────

    async def _emit(self, phase: str, task_name: str) -> None:
        """Emit ProactiveWatchRequestedEvent (watchlist.jobs) — bot's only responsibility here."""
        from src.watchlist.jobs import request_proactive_watch

        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            logger.warning(
                "scheduler.proactive_watch.skipped",
                phase=phase,
                reason="scheduler_user_id not configured",
            )
            return

        try:
            await request_proactive_watch(str(user_id), phase)
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error(
                "scheduler.proactive_watch.emit_error",
                phase=phase,
                error=str(exc),
            )
            await self._monitor.record_failure(task_name, exc)


# ---------------------------------------------------------------------------
# PortfolioSnapshotScheduler
# ---------------------------------------------------------------------------

# ICT = UTC+7  →  subtract 7h for UTC
_PORTFOLIO_SNAPSHOT_TIME = datetime.time(hour=1, minute=15, tzinfo=datetime.UTC)  # 08:15 ICT


class PortfolioSnapshotScheduler:
    """Emit PortfolioSnapshotRequestedEvent at 08:15 ICT (weekdays).

    Owner: bot segment — thin timing adapter only.
    All P&L logic lives in portfolio.PortfolioSnapshotListener.

    Timing:
        08:15 ICT
        This window allows PortfolioSnapshotListener to build the P&L snapshot
        and cache it in IntelligenceEngineListener before the engine cycle fires.

    Event chain:
        PortfolioSnapshotRequestedEvent  [bot → portfolio]
          → portfolio.PortfolioSnapshotListener
            → PnlService.get_portfolio_pnl()
            → PortfolioSnapshotReadyEvent (enriched)  [portfolio → core]
              → core.IntelligenceEngineListener._handle_portfolio_snapshot()
                → cached in _portfolio_context[user_id]
                  → injected into engine.run_cycle() context_hint at 08:35 ICT

    Graceful skip:
        - Weekends (weekday >= 5).
        - scheduler_user_id not configured → warning log, no event emitted.
        - All exceptions caught and recorded; never blocks other schedulers.

    No Discord output from this scheduler.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("portfolio_snapshot.morning")
        self._morning_task.start()
        logger.info("scheduler.portfolio_snapshot.started", time_ict="08:15")

    def stop(self) -> None:
        self._morning_task.cancel()
        logger.info("scheduler.portfolio_snapshot.stopped")

    @tasks.loop(time=_PORTFOLIO_SNAPSHOT_TIME)
    @guarded(JOB_PORTFOLIO_SNAPSHOT)
    async def _morning_task(self) -> None:
        if datetime.datetime.now(tz=datetime.UTC).weekday() >= 5:
            return
        await self._emit(phase="morning", task_name="portfolio_snapshot.morning")

    @_morning_task.before_loop
    async def _before_morning(self) -> None:
        await self._client.wait_until_ready()

    async def _emit(self, phase: str, task_name: str) -> None:
        """Emit PortfolioSnapshotRequestedEvent (portfolio.jobs) — bot's only responsibility here.

        portfolio.PortfolioSnapshotListener (subscribed at bootstrap) handles the rest:
        PnlService.get_portfolio_pnl() → build enriched snapshot → PortfolioSnapshotReadyEvent.
        """
        from src.portfolio.jobs import request_portfolio_snapshot

        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            logger.warning(
                "scheduler.portfolio_snapshot.skipped",
                phase=phase,
                reason="scheduler_user_id not configured",
            )
            return

        try:
            await request_portfolio_snapshot(str(user_id), phase)
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error(
                "scheduler.portfolio_snapshot.emit_error",
                phase=phase,
                error=str(exc),
            )
            await self._monitor.record_failure(task_name, exc)


# ---------------------------------------------------------------------------
# TrendBatchScheduler — pre-compute trend predictions before morning brief
# ---------------------------------------------------------------------------

# Note: 06:45 ICT = 23:45 UTC (previous calendar day in UTC terms).
# discord.ext.tasks resolves times correctly across midnight UTC boundaries.


# ---------------------------------------------------------------------------
# EodPortfolioSnapshotScheduler
# ---------------------------------------------------------------------------

_EOD_PORTFOLIO_SNAPSHOT_TIME = datetime.time(hour=8, minute=20, tzinfo=datetime.UTC)  # 15:20 ICT


class EodPortfolioSnapshotScheduler:
    """Write EOD P&L snapshot for all open positions at 15:20 ICT (weekdays).

    Owner: bot segment — thin timing adapter only.
    All snapshot logic lives in portfolio.jobs (EodSnapshotService).

    Timing:
        15:20 ICT — 5 min after market close (15:15 ICT).
        QuoteService cache should still hold closing prices at this point.

    Catch-up on start:
        If today is a weekday AND current ICT time > 15:20 AND no snapshot
        exists for today → run immediately on bot start.
        Handles server restarts after 15:20 without missing the day.

    No Discord output from this scheduler.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()

    def start(self) -> None:
        self._monitor.register_task("portfolio.eod_snapshot")
        self._eod_task.start()
        logger.info("scheduler.eod_portfolio_snapshot.started", time_ict="15:20")

    def stop(self) -> None:
        self._eod_task.cancel()
        logger.info("scheduler.eod_portfolio_snapshot.stopped")

    @tasks.loop(time=_EOD_PORTFOLIO_SNAPSHOT_TIME)
    @guarded(JOB_EOD_PORTFOLIO_SNAPSHOT)
    async def _eod_task(self) -> None:
        now_utc = datetime.datetime.now(tz=datetime.UTC)
        if now_utc.weekday() >= 5:
            return
        await self._run_snapshot(task_name="portfolio.eod_snapshot")

    @_eod_task.before_loop
    async def _before_eod(self) -> None:
        await self._client.wait_until_ready()
        await self._maybe_catchup()

    async def _maybe_catchup(self) -> None:
        """Run snapshot immediately on start if missed today's 15:20 job."""
        import datetime as dt

        _ICT_OFFSET = dt.timezone(dt.timedelta(hours=7))
        now_ict = dt.datetime.now(tz=_ICT_OFFSET)

        # Only weekdays
        if now_ict.weekday() >= 5:
            return

        # Only after 15:20 ICT
        cutoff = now_ict.replace(hour=15, minute=20, second=0, microsecond=0)
        if now_ict < cutoff:
            return

        # Check if snapshot already written today
        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            return

        try:
            from src.portfolio.jobs import has_eod_snapshot

            today = now_ict.date()
            if await has_eod_snapshot(str(user_id), today):
                logger.info(
                    "scheduler.eod_portfolio_snapshot.catchup_skipped",
                    reason="snapshot already exists for today",
                    date=str(today),
                )
                return

            logger.info(
                "scheduler.eod_portfolio_snapshot.catchup_running",
                date=str(today),
                user_id=str(user_id),
            )
            await self._run_snapshot(task_name="portfolio.eod_snapshot.catchup")

        except Exception as exc:
            logger.warning(
                "scheduler.eod_portfolio_snapshot.catchup_error",
                error=str(exc),
            )

    async def _run_snapshot(self, task_name: str) -> None:
        from src.portfolio.jobs import record_eod_snapshot

        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            logger.warning(
                "scheduler.eod_portfolio_snapshot.skipped",
                reason="scheduler_user_id not configured",
            )
            return

        try:
            await record_eod_snapshot(str(user_id))
            await self._monitor.record_success(task_name)

        except Exception as exc:
            logger.error(
                "scheduler.eod_portfolio_snapshot.error",
                error=str(exc),
            )
            await self._monitor.record_failure(task_name, exc)


# ---------------------------------------------------------------------------
# EodCloseCaptureScheduler — Wave C1
# ---------------------------------------------------------------------------
# 14:50 ICT: HOSE/HNX đã xong ATC (14:45) → chốt. 15:05 ICT: UPCoM (khớp tới 15:00)
# + mọi mã còn pending/lỗi ở lượt đầu.
_EOD_CLOSE_CAPTURE_TIMES = [
    datetime.time(hour=7, minute=50, tzinfo=datetime.UTC),  # 14:50 ICT
    datetime.time(hour=8, minute=5, tzinfo=datetime.UTC),  # 15:05 ICT
]
# From this ICT time on, a successful capture run is the final one for the day and
# triggers the after-close jobs (outcome filler).
_EOD_CLOSE_FINAL_ICT = datetime.time(hour=15, minute=5)


class EodCloseCaptureScheduler:
    """Chụp giá đóng cửa chính thức cho toàn bộ mã đang theo dõi — 14:50 + 15:05 ICT.

    Owner: bot segment — thin timing adapter only.
    Logic giá nằm ở market.jobs (QuoteService.capture_eod_close + thử lại 1 lần);
    scheduler chỉ lấy universe (readmodel: vị thế mở + watchlist + thesis active)
    và gọi một lần.

    Lý do tồn tại:
        Ngoài giờ QuoteService trả last_known = lần fetch cuối trong phiên. Không
        có job nào fetch trong cửa sổ 14:45–15:15 nên EOD snapshot (15:20), outcome
        filler (15:05) và dashboard dùng giá khớp 14:15–14:30 làm "giá đóng cửa".
        Job này chạy sau ATC, gắn Quote.close và persist để mọi consumer đọc chung.

    Đồng nhất với CTCK (market.price_reconciliation):
        - Mỗi mã chỉ chốt khi sàn của nó đã đóng giá (UPCoM không có ATC, khớp tới 15:00).
        - Open/close lấy theo nến ngày chính thức VCI (thiếu nến → bảng giá VCI), làm tròn
          theo bước giá — bất thường được log `price_reconcile.flagged`.

    Thứ tự trong ngày:
        14:50 chốt HOSE/HNX → 15:00 EOD brief → 15:05 chốt UPCoM → outcome filler
        (``after_close``, only once the 15:05 run succeeded) → 15:20 EOD snapshot
    Catch-up on start: ngày giao dịch, sau 14:50 ICT, chưa chụp hôm nay → chạy ngay.
    """

    def __init__(
        self,
        client: discord.Client,
        monitor: SchedulerMonitor | None = None,
        after_close: list[Callable[[], Awaitable[Any]]] | None = None,
    ) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()
        self._captured_date: datetime.date | None = None
        # Jobs that need the official close (S-23); each must be idempotent per day.
        self._after_close = list(after_close or [])

    def start(self) -> None:
        self._monitor.register_task("market.eod_close_capture")
        self._task.start()
        logger.info("scheduler.eod_close_capture.started", time_ict="14:50,15:05")

    def stop(self) -> None:
        self._task.cancel()
        logger.info("scheduler.eod_close_capture.stopped")

    @tasks.loop(time=_EOD_CLOSE_CAPTURE_TIMES)
    @guarded(JOB_EOD_CLOSE_CAPTURE)
    async def _task(self) -> None:
        await self._run("market.eod_close_capture")

    @_task.before_loop
    async def _before(self) -> None:
        await self._client.wait_until_ready()
        await self._maybe_catchup()

    @staticmethod
    def _now_ict() -> datetime.datetime:
        return datetime.datetime.now(tz=datetime.timezone(datetime.timedelta(hours=7)))

    async def _maybe_catchup(self) -> None:
        now_ict = self._now_ict()
        cutoff = now_ict.replace(hour=14, minute=50, second=0, microsecond=0)
        if now_ict < cutoff:
            return
        await self._run("market.eod_close_capture.catchup")

    async def _run(self, task_name: str) -> None:
        from src.market.jobs import run_eod_close_capture
        from src.market.trading_calendar import VNTradingCalendar

        now_ict = self._now_ict()
        today_ict = now_ict.date()
        if not VNTradingCalendar.is_trading_day(today_ict):
            return
        if self._captured_date != today_ict:
            try:
                tickers = await self._collect_universe()
                if not tickers:
                    logger.info("scheduler.eod_close_capture.empty_universe")
                else:
                    # Capture + one retry on adapter error live in market.jobs.
                    result = await run_eod_close_capture(tickers)
                    if not result.pending:
                        self._captured_date = today_ict
                await self._monitor.record_success(task_name)
            except Exception as exc:
                logger.error("scheduler.eod_close_capture.error", error=str(exc))
                await self._monitor.record_failure(task_name, exc)
                return
        if now_ict.time().replace(tzinfo=None) >= _EOD_CLOSE_FINAL_ICT:
            await self._run_after_close()

    async def _run_after_close(self) -> None:
        for job in self._after_close:
            try:
                await job()
            except Exception as exc:  # noqa: BLE001 — guarded jobs should not raise; belt and braces
                logger.error("scheduler.eod_close_capture.after_close_error", error=str(exc))

    async def _collect_universe(self) -> list[str]:
        """Vị thế mở + watchlist (mọi user) + thesis active của scheduler_user_id."""
        from src.readmodel.universe_query import eod_capture_tickers

        user_id = getattr(settings, "scheduler_user_id", None)
        return await eod_capture_tickers(str(user_id) if user_id else None)


# ---------------------------------------------------------------------------
# PlanCheckScheduler — kiểm tra "Kế hoạch nắm giữ" sau đóng cửa
# ---------------------------------------------------------------------------
_PLAN_CHECK_TIME = datetime.time(hour=8, minute=30, tzinfo=datetime.UTC)  # 15:30 ICT


class PlanCheckScheduler:
    """Một lượt kiểm tra mọi kế hoạch đang mở lúc 15:30 ICT ngày giao dịch.

    Thay cho drift giá (mỗi giờ), drift niềm tin, watchdog AI và kiểm tra thủng stop:
    dùng giá đóng cửa đã đối soát (chụp 14:50/15:05), không gọi AI, chỉ gửi MỘT embed
    cho các kế hoạch đổi đèn. Logic nằm ở thesis.jobs (plan_service); scheduler chỉ wire.
    Catch-up khi khởi động sau 15:30 mà hôm nay chưa chạy.
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()
        self._ran_date: datetime.date | None = None

    def start(self) -> None:
        self._monitor.register_task("plan.check")
        self._task.start()
        logger.info("scheduler.plan_check.started", time_ict="15:30")

    def stop(self) -> None:
        self._task.cancel()

    @tasks.loop(time=_PLAN_CHECK_TIME)
    @guarded(JOB_PLAN_CHECK)
    async def _task(self) -> None:
        await self._run("plan.check")

    @_task.before_loop
    async def _before(self) -> None:
        await self._client.wait_until_ready()
        now_ict = datetime.datetime.now(tz=datetime.timezone(datetime.timedelta(hours=7)))
        if now_ict.time() >= datetime.time(15, 30):
            await self._run("plan.check.catchup")

    async def _run(self, task_name: str) -> None:
        from src.market.trading_calendar import VNTradingCalendar

        today_ict = datetime.datetime.now(tz=datetime.timezone(datetime.timedelta(hours=7))).date()
        if not VNTradingCalendar.is_trading_day(today_ict) or self._ran_date == today_ict:
            return
        user_id = getattr(settings, "scheduler_user_id", None)
        if not user_id:
            logger.warning("scheduler.plan_check.skipped", reason="scheduler_user_id not set")
            return
        try:
            from src.thesis.jobs import run_plan_check

            changes = await run_plan_check(str(user_id), today_ict)
            self._ran_date = today_ict
            await self._monitor.record_success(task_name)
        except Exception as exc:
            logger.error("scheduler.plan_check.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)
            return
        if changes:
            await self._notify(changes)

    async def _notify(self, changes: list[Any]) -> None:
        from src.bot.commands.thesis_embeds import build_plan_digest_embed

        red = any(c.new_light == "do" for c in changes)
        channel_id = (getattr(settings, "alert_channel_id", None) if red else None) or getattr(
            settings, "morning_channel_id", None
        )
        if not channel_id:
            return
        channel = self._client.get_channel(int(channel_id))
        if channel is None:
            return
        now_utc = datetime.datetime.now(datetime.UTC)
        await channel.send(embed=build_plan_digest_embed(changes, now_utc))  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# DerivSimScheduler — giả lập HĐTL VN30 theo base rate, quét 5 phút
# ---------------------------------------------------------------------------
_DERIV_SIM_INTERVAL_MINUTES = 5


class DerivSimScheduler:
    """Mỗi 5 phút trong giờ giao dịch phái sinh (08:45–11:30, 13:00–14:45 ICT, ngày giao dịch):
    chạy một lần quét giả lập cho mọi người dùng đang bật, gửi MỘT embed / người khi sổ
    chính có sự kiện (mở/đóng/roll/cảnh báo margin). Logic ở portfolio.jobs (deriv_sim_service).

    Không gọi AI. Kênh: alert_channel_id (fallback morning_channel_id).
    """

    def __init__(self, client: discord.Client, monitor: SchedulerMonitor | None = None) -> None:
        self._client = client
        self._monitor = monitor or get_monitor()
        self._deriv: Any = None

    def start(self) -> None:
        self._monitor.register_task("deriv.sim")
        self._task.start()
        logger.info("scheduler.deriv_sim.started", interval_minutes=_DERIV_SIM_INTERVAL_MINUTES)

    def stop(self) -> None:
        self._task.cancel()

    @tasks.loop(minutes=_DERIV_SIM_INTERVAL_MINUTES)
    @guarded(JOB_DERIV_SIM)
    async def _task(self) -> None:
        await self.run_once(datetime.datetime.now(tz=datetime.UTC))

    @_task.before_loop
    async def _before(self) -> None:
        await self._client.wait_until_ready()

    def _derivatives(self) -> Any:
        if self._deriv is None:
            from src.portfolio.jobs import build_derivatives_service

            self._deriv = build_derivatives_service()
        return self._deriv

    async def run_once(self, now_utc: datetime.datetime) -> dict[str, list[Any]]:
        """Một lượt quét; trả {user_id: sự kiện sổ chính} (để test)."""
        from src.market.deriv_sim import is_trading_slot
        from src.market.trading_calendar import VNTradingCalendar
        from src.portfolio.jobs import run_deriv_sim_tick

        now_ict = now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=7)))
        hhmm = now_ict.hour * 100 + now_ict.minute
        if not is_trading_slot(now_ict.date(), hhmm, VNTradingCalendar.is_trading_day):
            return {}
        task_name = "deriv.sim"
        try:
            out = await run_deriv_sim_tick(self._derivatives(), now_utc, now_ict.date())
            await self._monitor.record_success(task_name)
        except Exception as exc:
            logger.error("scheduler.deriv_sim.error", error=str(exc))
            await self._monitor.record_failure(task_name, exc)
            return {}
        for uid, events in out.items():
            if events:
                await self._notify(events, now_utc)
                logger.info("scheduler.deriv_sim.notified", user_id=uid, events=len(events))
        return out

    async def _notify(self, events: list[Any], now_utc: datetime.datetime) -> None:
        from src.bot.commands.deriv_sim_embeds import build_deriv_sim_embed

        channel_id = getattr(settings, "alert_channel_id", None) or getattr(
            settings, "morning_channel_id", None
        )
        if not channel_id:
            return
        channel = self._client.get_channel(int(channel_id))
        if channel is None:
            logger.warning("scheduler.deriv_sim.channel_not_found", channel_id=channel_id)
            return
        try:
            await channel.send(embed=build_deriv_sim_embed(events, now_utc))  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001 — lỗi Discord không làm hỏng lượt quét
            logger.warning("scheduler.deriv_sim.send_failed", error=str(exc))


# ---------------------------------------------------------------------------
# OutboxWorker — deliver external side effects written to the outbox (plan §3.2)
# ---------------------------------------------------------------------------
_OUTBOX_INTERVAL_SECONDS = 20


class OutboxWorker:
    """Every 20 s: deliver due ``outbox`` rows whose kind has a handler in this process.

    Owner: bot segment — timing only. Claiming, retries and backoff live in
    ``platform.outbox.run_outbox_once`` (never raises); handlers are registered with
    ``platform.outbox.register_outbox_handler`` by the segment owning each side effect.
    Not wrapped in ``guarded``: it runs every day, needs no ledger, and logging
    ``job.start``/``job.end`` every 20 s would drown the logs — rounds that did work log
    ``outbox.round`` themselves.
    """

    def __init__(self, client: discord.Client, session_factory: Any = None) -> None:
        self._client = client
        self._session_factory = session_factory  # None → platform AsyncSessionLocal

    def start(self) -> None:
        self._task.start()
        logger.info("scheduler.outbox.started", interval_seconds=_OUTBOX_INTERVAL_SECONDS)

    def stop(self) -> None:
        self._task.cancel()

    @tasks.loop(seconds=_OUTBOX_INTERVAL_SECONDS)
    async def _task(self) -> None:
        await self.run_once()

    @_task.before_loop
    async def _before(self) -> None:
        await self._client.wait_until_ready()

    async def run_once(self) -> dict[str, int]:
        from src.platform.db import AsyncSessionLocal
        from src.platform.outbox import outbox_handlers, run_outbox_once

        try:
            factory = self._session_factory or AsyncSessionLocal
            return await run_outbox_once(factory, outbox_handlers())
        except Exception as exc:  # noqa: BLE001 — never kill the loop
            logger.error("scheduler.outbox.error", error_type=type(exc).__name__)
            return {"sent": 0, "failed": 0, "gave_up": 0}
