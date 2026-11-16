"""Scheduler: auto-evaluate expired decision horizons and persist AI lessons.

Owner: thesis segment (schedule trigger owned by bot/scheduler adapter).

This module is the bridge that closes the learning loop:

  DecisionLog (lesson_status='pending', outcome filled or horizon reached)
      |-- claim (FOR UPDATE SKIP LOCKED, status='running', committed)
      |-- evaluate_outcome()       → fill PnL + verdict (if not filled yet)
      |-- analyze_decision()       → ReplayAgent returns key_lesson + pattern
      |-- persist_lesson()         → write lesson/pattern back to DecisionLog

The bot runs it through the job runner (``thesis.jobs.run_decision_replay``),
both on the 15:15 cron and from the manual owner command.
No domain logic lives here — all rules stay in DecisionService + ReplayAgent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.platform.logging import get_logger

if TYPE_CHECKING:
    from src.thesis.decision_service import DecisionReplayEnvelope, DecisionService

logger = get_logger(__name__)


class DecisionReplayScheduler:
    """Orchestrates the nightly replay evaluation batch.

    Designed to be stateless — instantiate once per cron run, then discard.
    Inject DecisionService (with session, quote_service, replay_agent attached).
    """

    def __init__(self, decision_service: DecisionService) -> None:
        self._svc = decision_service

    async def run_pending(self) -> list[DecisionReplayEnvelope]:
        """Claim and process every decision that is still owed an AI lesson.

        Steps per claimed decision:
        1. evaluate_outcome()  — only if the outcome filler has not done it yet.
        2. analyze_decision()  — call ReplayAgent for lesson + pattern.
        3. persist_lesson()    — write key_lesson + pattern_detected, status ``done``.

        Rows are claimed (``lesson_status='running'``, committed) before any AI call,
        so a concurrent run never analyses the same decision twice. A failed AI call
        returns the row to ``pending`` (``failed`` after the max attempts) instead of
        losing the lesson. Errors per decision are caught and logged; others continue.

        Returns:
            List of DecisionReplayEnvelope for decisions whose lesson was settled.
        """
        claimed = await self._svc.claim_pending_replays()

        if not claimed:
            logger.info("replay_scheduler.no_pending")
            return []

        logger.info("replay_scheduler.start", pending_count=len(claimed))
        results: list[DecisionReplayEnvelope] = []

        for decision_id, ticker in [(row.id, row.ticker) for row in claimed]:
            try:
                envelope = await self._process_one(decision_id)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "replay_scheduler.decision_failed",
                    decision_id=decision_id,
                    ticker=ticker,
                    error_type=type(exc).__name__,
                    exc_info=True,
                )
                await self._release(decision_id, ai_failed=False)
                continue
            if envelope is not None:
                results.append(envelope)

        logger.info(
            "replay_scheduler.done",
            processed=len(results),
            not_settled=len(claimed) - len(results),
        )
        return results

    async def _release(self, decision_id: int, *, ai_failed: bool) -> None:
        try:
            await self._svc.release_replay_claim(decision_id, ai_failed=ai_failed)
        except Exception:  # noqa: BLE001 — the stale-claim timeout re-queues it
            logger.warning("replay_scheduler.release_failed", decision_id=decision_id)

    async def _process_one(self, decision_id: int) -> DecisionReplayEnvelope | None:
        """Full pipeline for a single claimed decision; None = not settled yet."""
        # Step 1: outcome evaluation (PnL + verdict), unless already filled
        if not await self._svc.is_outcome_evaluated(decision_id):
            await self._svc.evaluate_outcome(decision_id)
            logger.debug("replay_scheduler.outcome_evaluated", decision_id=decision_id)

        if not self._svc.has_replay_agent:
            # Nothing can produce the lesson now; keep it owed without counting.
            await self._release(decision_id, ai_failed=False)
            return None

        # Step 2: AI replay analysis
        envelope = await self._svc.analyze_decision(decision_id)
        if envelope.replay is None:
            # ReplayAgent swallows its own errors and returns None.
            await self._release(decision_id, ai_failed=True)
            return None
        logger.debug(
            "replay_scheduler.analysis_done",
            decision_id=decision_id,
            verdict=envelope.outcome_verdict,
        )

        # Step 3: persist lesson (marks lesson_status='done')
        await self._svc.persist_lesson(
            decision_id,
            key_lesson=getattr(envelope.replay, "key_lesson", None),
            pattern_detected=getattr(envelope.replay, "pattern_detected", None),
        )
        return envelope
