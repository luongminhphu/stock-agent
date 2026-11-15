"""PostMortemService — AI-driven lesson extraction when a thesis closes.

Owner: thesis segment.

Responsibilities:
  - Subscribe to ThesisClosedEvent (emitted by ThesisService.close / .invalidate)
  - Call AI to extract structured lesson: what worked, what failed, pattern label
  - Emit ThesisPostMortemReadyEvent for downstream consumers
    (ai.MemoryInjectionListener, bot.PostMortemSubscriber)

Non-responsibilities:
  - Does NOT write to DB — lesson persistence is done by MemoryInjectionListener
  - Does NOT send Discord messages — that is bot.PostMortemSubscriber
  - Does NOT modify the thesis record

AI prompt contract:
  Input:  thesis metadata + DecisionLog lessons (last 3 relevant entries)
  Output: PostMortemOutput (lesson, pattern, verdict, confidence, memory_tags)
"""

from __future__ import annotations

from typing import Any

from src.ai.agents.post_mortem import PostMortemAgent
from src.ai.schemas import PostMortemOutput
from src.platform.db import AsyncSessionLocal
from src.platform.event_bus import get_event_bus
from src.platform.events import ThesisClosedEvent, ThesisPostMortemReadyEvent
from src.platform.logging import get_logger

logger = get_logger(__name__)


class PostMortemService:
    """Subscribe ThesisClosedEvent → AI extraction → emit ThesisPostMortemReadyEvent.

    Instantiated as a singleton at bootstrap. session_factory is used per-call
    to avoid holding a long-lived session across the event bus queue.
    """

    def __init__(self, agent: PostMortemAgent, session_factory: Any = None) -> None:
        self._agent = agent
        self._session_factory = session_factory or AsyncSessionLocal

    def register(self) -> None:
        bus = get_event_bus()
        bus.subscribe_handler(ThesisClosedEvent, self._handle)
        logger.info("post_mortem_service.registered")

    async def _handle(self, event: ThesisClosedEvent) -> None:
        logger.info(
            "post_mortem_service.started",
            thesis_id=event.thesis_id,
            ticker=event.ticker,
            close_reason=event.close_reason,
        )
        try:
            lesson_context = await self._build_lesson_context(event)
            output = await self._run_ai(event, lesson_context)
            await self._emit(event, output)
        except Exception as exc:
            logger.error(
                "post_mortem_service.failed",
                thesis_id=event.thesis_id,
                ticker=event.ticker,
                error=str(exc),
            )
            # Fail silently — post-mortem is non-blocking for the investor

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _build_lesson_context(self, event: ThesisClosedEvent) -> str:
        """Pull recent DecisionLog lessons to ground the AI prompt."""
        try:
            async with self._session_factory() as session:
                from src.thesis.lesson_service import LessonService

                svc = LessonService(session)
                return await svc.build_lesson_context(
                    event.user_id,
                    ticker=event.ticker,
                    limit=3,
                    lookback_days=180,
                )
        except Exception as exc:
            logger.warning(
                "post_mortem_service.lesson_context_failed",
                error=str(exc),
            )
            return ""

    async def _run_ai(self, event: ThesisClosedEvent, lesson_context: str) -> PostMortemOutput:
        pnl_str = (
            f"{event.outcome_pnl_pct:+.1f}%"
            if event.outcome_pnl_pct is not None
            else "not yet available"
        )
        return await self._agent.analyze(
            ticker=event.ticker,
            title=event.thesis_title,
            summary=event.thesis_summary,
            close_reason=event.close_reason,
            pnl_str=pnl_str,
            lesson_context=lesson_context,
        )

    async def _emit(self, event: ThesisClosedEvent, output: PostMortemOutput) -> None:
        result = ThesisPostMortemReadyEvent(
            thesis_id=event.thesis_id,
            user_id=event.user_id,
            ticker=event.ticker,
            close_reason=event.close_reason,
            thesis_title=event.thesis_title,
            lesson=output.lesson,
            pattern=output.pattern,
            verdict=output.verdict,
            confidence=output.confidence,
            outcome_pnl_pct=event.outcome_pnl_pct,
            memory_tags=tuple(output.memory_tags),
        )
        bus = get_event_bus()
        await bus.publish(result)
        logger.info(
            "post_mortem_service.emitted",
            thesis_id=event.thesis_id,
            ticker=event.ticker,
            verdict=output.verdict,
            pattern=output.pattern,
        )
