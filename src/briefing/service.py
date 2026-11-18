"""Briefing service — morning brief and end-of-day brief generation.

Owner: briefing segment.

PR 2F (owner direction 18/11/2026): no forecasts, no signals, no market lean. A brief
mentions ONLY metrics at an extreme percentile of their own history (<= P5 or >= P95, point
in time), each with its value, a frequency ("x/n phiên"), n and the data period:

1. tickers = the user's watchlist; ``StatsService.extremes(tickers)`` adds VN-Index.
2. Deterministic lines (``briefing.extremes``). Nothing extreme -> the single sentence
   ``NO_EXTREMES`` and no AI call.
3. ``BriefingAgent.explain_extremes`` reads the lines in plain Vietnamese. The agent rejects a
   forecast / recommendation, retries once with a stricter rule, then gives up (``None``);
   this service checks the text again. Rejected or failed AI text -> deterministic headline,
   no summary.
4. The ``BriefOutput`` is persisted as JSON (``BriefSnapshot.content``) and returned.

The verdict-era context (P&L, thesis health, risk narrative, lessons, investor profile,
prioritized actions, ticker signals) is no longer collected or rendered. The constructor still
accepts those collaborators so existing wiring keeps working.

The session is injected by the caller, who owns the transaction boundary.

``stats_service`` (``market.StatsService``) is injected; when omitted it is resolved lazily
from ``platform.bootstrap.get_stats_service`` (same pattern as ``thesis.PreTradeService``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.ai.schemas import BriefOutput
from src.briefing import extremes as extremes_text
from src.briefing.formatter import format_brief
from src.briefing.repository import BriefSnapshotRepository
from src.platform.logging import get_logger
from src.stats.extremes import ExtremesReport
from src.stats.language import find_forbidden

if TYPE_CHECKING:
    from src.ai.agents.briefing import BriefingAgent
    from src.watchlist.service import WatchlistService

logger = get_logger(__name__)

_PHASE_LABEL = {"morning": "Morning Brief", "eod": "EOD Brief"}


@dataclass
class BriefResult:
    snapshot_id: int | None
    text: str
    tickers: list[str] = field(default_factory=list)
    output: Any | None = field(default=None)  # BriefOutput


class BriefingService:
    """Builds the extremes-only brief and delegates its plain reading to BriefingAgent.

    Constructor arguments
    ---------------------
    session            — AsyncSession (transaction owner is the caller).
    briefing_agent     — BriefingAgent (AI reading of the numbers).
    watchlist_service  — WatchlistService (get tickers).
    stats_service      — market.StatsService (``extremes``). Optional: resolved from
                         bootstrap when omitted; unavailable -> the brief says so.
    Other keyword arguments (pnl_service, thesis_service, quote_service, risk_narrator,
    lesson_service, investor_profile_service, ...) are accepted and ignored since PR 2F.
    """

    def __init__(
        self,
        session: AsyncSession,
        briefing_agent: BriefingAgent,
        watchlist_service: WatchlistService,
        stats_service: Any = None,
        **_legacy: Any,
    ) -> None:
        self._session = session
        self._agent = briefing_agent
        self._watchlist_service = watchlist_service
        self._stats_service = stats_service
        self._repo = BriefSnapshotRepository(session)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def generate_morning_brief(self, user_id: str) -> BriefResult:
        """Generate the morning brief for a user."""
        return await self._generate(user_id, "morning")

    async def generate_eod_brief(self, user_id: str) -> BriefResult:
        """Generate the end-of-day brief for a user."""
        return await self._generate(user_id, "eod")

    async def record_feedback(
        self,
        brief_snapshot_id: int,
        user_id: str,
        outcome: str,
    ) -> None:
        """Record user feedback for a brief snapshot."""
        from src.briefing.models import BriefFeedback

        feedback = BriefFeedback(
            brief_snapshot_id=brief_snapshot_id,
            user_id=user_id,
            outcome=outcome,
        )
        await self._repo.save_feedback(feedback)

        # Wave E3a — dual-write vào feedback ledger (ai.memory) qua event, best-effort.
        try:
            from src.briefing.models import BriefSnapshot
            from src.platform.event_bus import publish_after_commit
            from src.platform.events import BriefFeedbackRecordedEvent

            snapshot = await self._session.get(BriefSnapshot, brief_snapshot_id)
            # A-02: the ledger must only see feedback that was committed.
            publish_after_commit(
                self._session,
                BriefFeedbackRecordedEvent(
                    brief_snapshot_id=brief_snapshot_id,
                    user_id=user_id,
                    outcome=outcome,
                    brief_type=str(getattr(snapshot, "phase", "") or ""),
                ),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "briefing.feedback_event_publish_failed",
                snapshot_id=brief_snapshot_id,
                error=str(exc),
            )

    # ------------------------------------------------------------------
    # Brief building
    # ------------------------------------------------------------------

    async def _generate(self, user_id: str, phase: str) -> BriefResult:
        tickers = await self._get_tickers(user_id)
        report = await self._extremes(tickers)
        output = await self._build_output(report, phase, user_id)
        text = format_brief(output, brief_type=_PHASE_LABEL[phase])
        snapshot_id = await self._persist_snapshot(
            user_id=user_id, brief_type=phase, brief_text=text, tickers=tickers, output=output
        )
        logger.info(
            "briefing.generated",
            phase=phase,
            ticker_count=len(tickers),
            extremes=len(report.items) if report is not None else None,
            summary_source=output.summary_source,
        )
        return BriefResult(snapshot_id=snapshot_id, text=text, tickers=tickers, output=output)

    async def _build_output(
        self, report: ExtremesReport | None, phase: str, user_id: str
    ) -> BriefOutput:
        if report is None:
            return BriefOutput(headline=extremes_text.UNAVAILABLE)
        if not report.items:
            return BriefOutput(headline=extremes_text.NO_EXTREMES)
        lines = extremes_text.extreme_lines(report)
        reading = await self._explain(report, phase, user_id)
        if reading is None:
            return BriefOutput(headline=extremes_text.headline(report), extremes=lines)
        headline, summary = reading
        return BriefOutput(headline=headline, summary=summary, extremes=lines, summary_source="ai")

    async def _explain(
        self, report: ExtremesReport, phase: str, user_id: str
    ) -> tuple[str, str] | None:
        """AI reading of the lines; None keeps the deterministic text."""
        try:
            result = await self._agent.explain_extremes(
                extremes_text.facts_for_ai(report, phase),
                session=self._session,
                user_id=user_id,
            )
        except Exception as exc:  # noqa: BLE001 — AI down/over budget: keep the numbers
            logger.warning("briefing.explain_failed", phase=phase, error_type=type(exc).__name__)
            return None
        if result is None:
            return None
        found = sorted({n for t in (result.headline, result.summary) for n in find_forbidden(t)})
        if found:  # defence in depth: the agent already validates and retries once
            logger.warning("ai.briefing.language_rejected", phase=phase, found=found)
            return None
        return result.headline, result.summary

    async def _get_tickers(self, user_id: str) -> list[str]:
        try:
            return list(await self._watchlist_service.get_tickers(user_id))
        except Exception as exc:  # noqa: BLE001 — empty watchlist still gets VN-Index
            logger.warning("briefing.get_tickers.failed", error_type=type(exc).__name__)
            return []

    def _stats(self) -> Any | None:
        if self._stats_service is None:
            try:
                from src.platform.bootstrap import get_stats_service  # noqa: PLC0415

                self._stats_service = get_stats_service()
            except Exception as exc:  # noqa: BLE001 — not bootstrapped: stats unavailable
                logger.warning("briefing.stats_unwired", error_type=type(exc).__name__)
                return None
        return self._stats_service

    async def _extremes(self, tickers: list[str]) -> ExtremesReport | None:
        """Extremes of ``tickers`` + VN-Index; None when they cannot be computed."""
        stats_service = self._stats()
        if stats_service is None:
            return None
        try:
            result = await stats_service.extremes(tickers)
        except Exception as exc:  # noqa: BLE001 — the brief says the check did not run
            logger.warning("briefing.extremes_failed", error_type=type(exc).__name__)
            return None
        if not isinstance(result, ExtremesReport):
            logger.info("briefing.extremes_unavailable", reason=getattr(result, "reason", None))
            return None
        if result.skipped:
            logger.info("briefing.extremes_skipped", metrics=len(result.skipped))
        return result

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    async def _persist_snapshot(
        self,
        user_id: str,
        brief_type: str,
        brief_text: str,
        tickers: list[str],
        output: Any = None,
    ) -> int | None:
        """Persist a BriefSnapshot to the database.

        content is stored as JSON (output.model_dump_json()) so that
        readmodel.dashboard_service.get_brief_latest() can deserialize it
        into a dict and populate BriefResponse fields correctly.

        brief_text (Discord markdown) is NOT stored here — it is used
        only by the bot formatter after this method returns.

        Fallback chain for content serialization:
          1. output.model_dump_json()  — Pydantic v2 (preferred)
          2. output.json()             — Pydantic v1 compat
          3. str(output)               — last resort (may not be valid JSON)
        """
        try:
            from src.briefing.models import BriefSnapshot

            if output is not None:
                model_dump_json = getattr(output, "model_dump_json", None)
                if callable(model_dump_json):
                    content = model_dump_json()
                else:
                    # Pydantic v1 fallback
                    json_method = getattr(output, "json", None)
                    content = json_method() if callable(json_method) else str(output)
            else:
                content = brief_text

            snapshot = BriefSnapshot(
                user_id=user_id,
                phase=brief_type,
                content=content,
                tickers=",".join(tickers) if tickers else None,
            )
            saved = await self._repo.save(snapshot)
            return saved.id
        except Exception as exc:
            logger.warning(
                "briefing.snapshot.failed",
                user_id=user_id,
                brief_type=brief_type,
                error=str(exc),
            )
            return None
