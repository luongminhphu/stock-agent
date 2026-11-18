"""BriefingAgent — reads the briefing's extremes section in plain Vietnamese.

Owner: ai segment.
Callers: briefing.BriefingService.

PR 2F (owner direction 18/11/2026): the brief mentions only metrics at an extreme percentile
of their own history (<= P5 or >= P95), with n and the data period. The agent no longer
returns a market sentiment, ticker signals or prioritized actions; it reads the deterministic
lines passed as plain data and returns a ``BriefExtremesExplanation``. Every string goes
through ``stats.language``: a forecast or a recommendation triggers one retry with a stricter
instruction, then the text is dropped (``None``, logged as ``ai.briefing.language_rejected``)
so the caller keeps its deterministic lines.

No business logic, no DB access, no Discord formatting.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from src.ai.client import AIClient
from src.ai.prompts.brief import SPEC, STRICT_RETRY_RULE, SYSTEM_PROMPT, build_extremes_prompt
from src.ai.schemas import BriefExtremesExplanation
from src.platform.logging import get_logger
from src.stats.common import MAX_SUMMARY_SENTENCES
from src.stats.language import count_sentences, find_forbidden

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

_MAX_ATTEMPTS = 2  # first answer + one stricter retry


def explanation_problems(explanation: BriefExtremesExplanation) -> list[str]:
    """Why an explanation cannot be shown (empty list = acceptable)."""
    problems: list[str] = []
    for text in (explanation.headline, explanation.summary):
        for name in find_forbidden(text):
            if name not in problems:
                problems.append(name)
    if count_sentences(explanation.headline) > 1:
        problems.append("tiêu đề dài hơn 1 câu")
    if count_sentences(explanation.summary) > MAX_SUMMARY_SENTENCES:
        problems.append(f"tóm tắt dài hơn {MAX_SUMMARY_SENTENCES} câu")
    return problems


class BriefingAgent:
    """Explains the extremes section of a brief.

    Args:
        client:   Injected AIClient with retry/circuit-breaker/budget.
        narrator: Ignored since PR 2F (the brief no longer carries a portfolio narrative);
                  accepted so existing wiring keeps working.
    """

    def __init__(self, client: AIClient, narrator: Any = None) -> None:  # noqa: ARG002
        self._client = client

    async def explain_extremes(
        self,
        facts: Mapping[str, Any],
        *,
        session: AsyncSession | None = None,
        user_id: str | None = None,
    ) -> BriefExtremesExplanation | None:
        """Plain-language reading of ``facts``; None when every attempt was rejected.

        AI transport errors (timeout, budget, circuit open, unparsable JSON) propagate: the
        caller decides the fallback.
        """
        phase = str(facts.get("phase") or "")
        user_prompt = build_extremes_prompt(facts)
        system_prompt = SYSTEM_PROMPT
        problems: list[str] = []
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            result: BriefExtremesExplanation = await self._client.chat(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema=BriefExtremesExplanation,
                max_tokens=SPEC.max_tokens,
                purpose="briefing_extremes",
            )
            problems = explanation_problems(result)
            if not problems:
                logger.info("ai.briefing.explained", phase=phase, attempt=attempt)
                await _log_brief_interaction(session, user_id, result, facts, phase)
                return result
            if attempt == _MAX_ATTEMPTS:
                break
            logger.info("ai.briefing.language_retry", phase=phase, found=problems)
            system_prompt = (
                f"{SYSTEM_PROMPT}\n\n{STRICT_RETRY_RULE.format(found=', '.join(problems))}"
            )
        logger.warning("ai.briefing.language_rejected", phase=phase, found=problems)
        return None


async def _log_brief_interaction(
    session: Any,
    user_id: str | None,
    result: BriefExtremesExplanation,
    facts: Mapping[str, Any],
    phase: str,
) -> None:
    """Fire-and-forget memory log (Layer 2). Never raises."""
    if session is None or not user_id:
        return
    try:
        from src.ai.memory.memory_service import InteractionEntry, MemoryService

        tickers = sorted(
            {
                str(i.get("ticker"))
                for i in facts.get("items") or []
                if isinstance(i, Mapping) and i.get("ticker")
            }
        )
        entry = InteractionEntry(
            user_id=user_id,
            agent_type="briefing",
            trigger=f"{phase}_brief" if phase else "brief",
            tickers=tickers[:10],
            ai_key_points=result.summary,
        )
        await MemoryService.log_interaction(session, entry)
    except Exception as exc:  # noqa: BLE001 — memory is best effort
        logger.warning("briefing_agent.memory_log_failed", error_type=type(exc).__name__)
