"""PR 3B — GlossarySuggestAgent drafts are validated; rejected twice -> None."""

from __future__ import annotations

from typing import Any

from src.ai.agents.glossary_suggest import (
    TERM_MAX,
    GlossarySuggestAgent,
    GlossarySuggestion,
    suggestion_problems,
)
from src.glossary.models import TERM_MAX as GLOSSARY_TERM_MAX
from src.glossary.models import TEXT_MAX as GLOSSARY_TEXT_MAX

GOOD = GlossarySuggestion(
    definition="Free float là số cổ phiếu được tự do mua bán trên sàn.",
    example="Công ty có 100 triệu cổ, cổ đông lớn giữ 70 triệu thì Free float là 30 triệu cổ.",
    why="Free float nhỏ thì giá dễ biến động mạnh.",
    level="co_ban",
)


class FakeClient:
    def __init__(self, *answers: GlossarySuggestion) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    async def chat(self, **kwargs: Any) -> GlossarySuggestion:
        self.calls.append(kwargs)
        return self.answers.pop(0)


def _agent(fake: FakeClient) -> GlossarySuggestAgent:
    return GlossarySuggestAgent(fake)  # type: ignore[arg-type]


def test_caps_match_glossary_columns() -> None:
    from src.ai.agents.glossary_suggest import TEXT_MAX

    assert TERM_MAX == GLOSSARY_TERM_MAX and TEXT_MAX == GLOSSARY_TEXT_MAX


async def test_good_draft_without_cache() -> None:
    fake = FakeClient(GOOD)
    assert await _agent(fake).suggest("Free float") == GOOD
    assert "Free float" in fake.calls[0]["user_prompt"]
    assert "cache_ttl" not in fake.calls[0]


async def test_two_sentence_definition_then_forecast_is_none() -> None:
    two = GOOD.model_copy(update={"definition": "Câu một. Câu hai."})
    forecast = GOOD.model_copy(update={"why": "Giá sẽ tăng khi Free float nhỏ."})
    fake = FakeClient(two, forecast)
    assert await _agent(fake).suggest("Free float") is None
    assert len(fake.calls) == 2 and "bị từ chối" in fake.calls[1]["system_prompt"]


def test_problems_and_level_coercion() -> None:
    assert suggestion_problems(GOOD) == []
    assert suggestion_problems(GOOD.model_copy(update={"example": ""})) == ["thiếu example"]
    coerced = GlossarySuggestion.model_validate({"definition": "x.", "level": "expert"})
    assert coerced.level == "co_ban"
