"""PR 2F — BriefingAgent only re-reads the extremes section; forecasts are rejected."""

from __future__ import annotations

from typing import Any

import pytest

from src.ai.agents.briefing import BriefingAgent, explanation_problems
from src.ai.client import AIError
from src.ai.prompts.brief import SPEC, STRICT_RETRY_RULE, SYSTEM_PROMPT, build_extremes_prompt
from src.ai.schemas import BriefExtremesExplanation
from tests.ai.conftest import MockPerplexityClient

LINE = (
    "VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này "
    "hoặc thấp hơn (≤P5)."
)
FACTS: dict[str, Any] = {
    "phase": "morning",
    "n_checked": 8,
    "items": [
        {
            "ticker": "VNINDEX",
            "metric": "VN-Index lợi nhuận 20 phiên",
            "value": "−8,5%",
            "side": "thấp",
            "frequency": "chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này hoặc thấp hơn",
            "n": 2450,
            "period": "từ 01/2016 đến 11/2026",
            "line": LINE,
        }
    ],
}

GOOD = BriefExtremesExplanation(
    headline="Lợi nhuận 20 phiên của VN-Index ở mức thấp hiếm gặp",
    summary="Chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 có lợi nhuận 20 phiên thấp như vậy.",
)
FORECAST = BriefExtremesExplanation(headline="VN-Index sẽ hồi phục", summary="Sắp đáy.")
RECOMMEND = BriefExtremesExplanation(headline="Mức thấp", summary="Nhà đầu tư nên mua thêm.")


class FakeClient:
    def __init__(self, *answers: BriefExtremesExplanation | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    async def chat(self, **kwargs: Any) -> BriefExtremesExplanation:
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_schema_and_prompt_carry_no_verdict() -> None:
    assert set(BriefExtremesExplanation.model_fields) == {"headline", "summary"}
    assert SPEC.output_schema is BriefExtremesExplanation
    for stale in ("ACT_TODAY", "prioritized_actions", "sentiment", "RISK_ON", "ticker_summaries"):
        assert stale not in SYSTEM_PROMPT


def test_prompt_carries_numbers_as_data() -> None:
    p = build_extremes_prompt(FACTS)
    assert '<data source="extremes">' in p and p.count("</data>") == 1
    assert "12/2.450 phiên" in p and '"n": 2450' in p
    assert "bản tin sáng" in p


def test_problems_detect_forecast_recommendation_and_length() -> None:
    assert explanation_problems(GOOD) == []
    assert explanation_problems(FORECAST)
    assert explanation_problems(RECOMMEND)
    long = BriefExtremesExplanation(headline="Mức thấp", summary="Một. Hai. Ba.")
    assert any("2 câu" in p for p in explanation_problems(long))


@pytest.mark.asyncio
async def test_valid_answer_is_returned_without_retry() -> None:
    client = FakeClient(GOOD)
    out = await BriefingAgent(client).explain_extremes(FACTS)  # type: ignore[arg-type]
    assert out == GOOD
    assert len(client.calls) == 1
    assert client.calls[0]["response_schema"] is BriefExtremesExplanation
    assert client.calls[0]["purpose"] == "briefing_extremes"


@pytest.mark.asyncio
async def test_forecast_is_retried_once_with_stricter_rule() -> None:
    client = FakeClient(FORECAST, GOOD)
    out = await BriefingAgent(client).explain_extremes(FACTS)  # type: ignore[arg-type]
    assert out == GOOD
    assert len(client.calls) == 2
    strict = STRICT_RETRY_RULE.split("\n", 1)[0]
    assert strict not in client.calls[0]["system_prompt"]
    assert strict in client.calls[1]["system_prompt"]


@pytest.mark.asyncio
async def test_rejected_twice_returns_none_and_logs(monkeypatch) -> None:
    import src.ai.agents.briefing as mod

    events: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            events.append((event, kw))

        def warning(self, event: str, **kw: Any) -> None:
            events.append((event, kw))

    monkeypatch.setattr(mod, "logger", _Log())
    client = FakeClient(FORECAST, RECOMMEND)
    out = await BriefingAgent(client).explain_extremes(FACTS)  # type: ignore[arg-type]
    assert out is None
    assert len(client.calls) == 2
    rejected = [kw for e, kw in events if e == "ai.briefing.language_rejected"]
    assert rejected and rejected[0]["phase"] == "morning" and rejected[0]["found"]


@pytest.mark.asyncio
async def test_transport_errors_propagate() -> None:
    client = FakeClient(TimeoutError("slow"))
    with pytest.raises(TimeoutError):
        await BriefingAgent(client).explain_extremes(FACTS)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_schema_invalid_payload_raises_from_client() -> None:
    agent = BriefingAgent(MockPerplexityClient({"headline": 123}))  # type: ignore[arg-type]
    with pytest.raises(AIError, match="Failed to parse"):
        await agent.explain_extremes(FACTS)
