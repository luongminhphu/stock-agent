"""PreTradeAgent — explains the /pretrade Base rate card in plain Vietnamese.

Owner: ai segment.
Callers: thesis.PreTradeService.

PR 2E (owner direction 18/11/2026): the app neither forecasts nor gives buy/sell signals. The
agent no longer returns a verdict; it reads deterministic numbers passed as plain data and
returns a ``PretradeExplanation``. Every string goes through ``stats.language``: a forecast or
a recommendation triggers one retry with a stricter instruction, then the text is dropped
(``None``) so the caller keeps its deterministic summary.

No business logic, no DB access, no Discord formatting, no response cache (pretrade).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.ai.client import AIClient
from src.ai.prompts.pretrade import SPEC, STRICT_RETRY_RULE, SYSTEM_PROMPT, build_pretrade_prompt
from src.ai.schemas import PretradeExplanation
from src.platform.logging import get_logger
from src.stats.common import MAX_SUMMARY_SENTENCES
from src.stats.language import count_sentences, find_forbidden

logger = get_logger(__name__)

_MAX_ATTEMPTS = 2  # first answer + one stricter retry


def explanation_problems(explanation: PretradeExplanation) -> list[str]:
    """Why an explanation cannot be shown (empty list = acceptable)."""
    problems: list[str] = []
    for text in (explanation.summary, *explanation.points):
        for name in find_forbidden(text):
            if name not in problems:
                problems.append(name)
    if count_sentences(explanation.summary) > MAX_SUMMARY_SENTENCES:
        problems.append(f"tóm tắt dài hơn {MAX_SUMMARY_SENTENCES} câu")
    return problems


class PreTradeAgent:
    """Explains Base rate card numbers.

    Args:
        client: Injected AIClient with retry/circuit-breaker/budget.
    """

    def __init__(self, client: AIClient) -> None:
        self._client = client

    async def explain(self, facts: Mapping[str, Any]) -> PretradeExplanation | None:
        """Plain-language reading of ``facts``; None when every attempt was rejected.

        AI transport errors (timeout, budget, circuit open, unparsable JSON) propagate: the
        caller decides the fallback.
        """
        ticker = str(facts.get("ticker") or "")
        user_prompt = build_pretrade_prompt(facts)
        system_prompt = SYSTEM_PROMPT
        problems: list[str] = []
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            result: PretradeExplanation = await self._client.chat(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema=PretradeExplanation,
                max_tokens=SPEC.max_tokens,
                purpose="pretrade_explain",
            )
            problems = explanation_problems(result)
            if not problems:
                logger.info("ai.pretrade.explained", ticker=ticker, attempt=attempt)
                return result
            if attempt == _MAX_ATTEMPTS:
                break
            logger.info("ai.pretrade.language_retry", ticker=ticker, found=problems)
            system_prompt = (
                f"{SYSTEM_PROMPT}\n\n{STRICT_RETRY_RULE.format(found=', '.join(problems))}"
            )
        logger.warning("ai.pretrade.language_rejected", ticker=ticker, found=problems)
        return None
