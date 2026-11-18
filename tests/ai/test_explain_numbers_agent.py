"""PR 3B — ExplainNumbersAgent: plain 1–2 sentence readings, forecasts dropped, cached."""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.ai.agents.explain_numbers import (
    EXPLAIN_CACHE_TTL,
    NUMBERS_JSON_MAX,
    ExplainNumbersAgent,
    NumbersExplanation,
    text_problems,
)
from src.ai.client import AIClient, AIError

NUMBERS: dict[str, Any] = {"win": 7, "n": 11, "period": "01/2016–11/2026", "p90": 0.12}
GOOD = "7/11 lần trước trong giai đoạn 01/2016–11/2026 có lãi sau 20 phiên."
FORECAST = "Cổ phiếu sẽ tăng trong 20 phiên tới."


class FakeClient:
    def __init__(self, *answers: str | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    async def chat(self, **kwargs: Any) -> NumbersExplanation:
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return NumbersExplanation(text=answer)


def _agent(fake: FakeClient) -> ExplainNumbersAgent:
    return ExplainNumbersAgent(fake)  # type: ignore[arg-type]


async def test_good_answer_passes_with_kind_and_numbers_in_prompt() -> None:
    fake = FakeClient(GOOD)
    assert await _agent(fake).explain("baserate", NUMBERS) == GOOD
    call = fake.calls[0]
    assert "baserate" in call["user_prompt"] and '"n":11' in call["user_prompt"]
    assert call["cache_ttl"] == EXPLAIN_CACHE_TTL and call["purpose"] == "explain_numbers"
    assert "Cấp độ: Cơ bản" in call["system_prompt"]


async def test_forecast_twice_returns_none_after_one_stricter_retry() -> None:
    fake = FakeClient(FORECAST, "Giá sẽ tăng tiếp.")
    assert await _agent(fake).explain("drawdown", NUMBERS) is None
    assert len(fake.calls) == 2
    assert "bị từ chối" not in fake.calls[0]["system_prompt"]
    assert "bị từ chối" in fake.calls[1]["system_prompt"]


async def test_retry_can_recover() -> None:
    fake = FakeClient("Nên mua thêm.", GOOD)
    assert await _agent(fake).explain("liquidity", NUMBERS) == GOOD


async def test_ai_errors_propagate() -> None:
    with pytest.raises(AIError):
        await _agent(FakeClient(AIError("boom"))).explain("x", NUMBERS)


async def test_numbers_over_cap_rejected_before_any_call() -> None:
    fake = FakeClient(GOOD)
    with pytest.raises(ValueError):
        await _agent(fake).explain("x", {"a": "x" * NUMBERS_JSON_MAX})
    assert fake.calls == []


def test_text_problems() -> None:
    assert text_problems(GOOD, "co_ban") == []
    assert text_problems("Một. Hai. Ba.", "co_ban") == ["dài hơn 2 câu"]
    assert text_problems("", "co_ban")
    p90 = "P90 của 11 đợt là 12%."
    assert text_problems(p90, "co_ban") and text_problems(p90, "chuyen_sau") == []
    assert text_problems("Giá sẽ giảm.", "chuyen_sau")


async def test_level_changes_prompt() -> None:
    fake = FakeClient(GOOD)
    await _agent(fake).explain("x", NUMBERS, "chuyen_sau")
    assert "Cấp độ: Chuyên sâu" in fake.calls[0]["system_prompt"]


class _Counting:
    def __init__(self, text: str) -> None:
        self.text = text
        self.n = 0

    async def __call__(self, messages: Any, **_: Any) -> dict[str, Any]:
        self.n += 1
        return {"choices": [{"message": {"content": json.dumps({"text": self.text})}}]}


async def test_same_numbers_hit_the_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    client = AIClient(api_key="test")
    counter = _Counting(GOOD)
    monkeypatch.setattr(client, "chat_completion", counter)
    agent = ExplainNumbersAgent(client)
    try:
        assert await agent.explain("baserate", NUMBERS) == GOOD
        reordered = dict(reversed(list(NUMBERS.items())))  # key order does not matter
        assert await agent.explain("baserate", reordered) == GOOD
        assert counter.n == 1
        await agent.explain("baserate", {**NUMBERS, "n": 12})
        await agent.explain("drawdown", NUMBERS)
        await agent.explain("baserate", NUMBERS, "chuyen_sau")
        assert counter.n == 4
    finally:
        await client.aclose()
