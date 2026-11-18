"""PR 2E — PreTradeAgent only explains numbers; forecasts/recommendations are rejected."""

from __future__ import annotations

from typing import Any

import pytest

from src.ai.agents.pretrade import PreTradeAgent, explanation_problems
from src.ai.prompts.pretrade import SPEC, STRICT_RETRY_RULE, SYSTEM_PROMPT, build_pretrade_prompt
from src.ai.schemas import PreTradeCheckOutput, PretradeExplanation

FACTS: dict[str, Any] = {
    "ticker": "FPT",
    "intended_action": "BUY",
    "quantity": 1000,
    "baserate": {
        "summary": "Từ 01/2016 đến 06/2026, với FPT, khi giá Close trên MA50 và giá Close "
        "trên MA200: 29/47 lần giá cao hơn sau 1 tháng (mức giữa +2,1%).",
        "horizons": [{"horizon": 20, "n_episodes": 47, "p10": -0.06, "p50": 0.021, "p90": 0.09}],
    },
    "risk_checks": [],
}

GOOD = PretradeExplanation(
    summary="Từ 01/2016 đến 06/2026 có 47 lần FPT ở trạng thái này, 29 lần giá cao hơn sau "
    "1 tháng. Một nửa số lần kết quả thấp hơn +2,1%.",
    points=["P10 là −6%: 1/10 số lần kết quả còn thấp hơn mức này."],
)
FORECAST = PretradeExplanation(summary="FPT sẽ tăng trong tháng tới.", points=[])
RECOMMEND = PretradeExplanation(summary="Số liệu ổn.", points=["Nhà đầu tư nên mua thêm."])


class FakeClient:
    def __init__(self, *answers: PretradeExplanation | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    async def chat(self, **kwargs: Any) -> PretradeExplanation:
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_schema_has_no_verdict_fields() -> None:
    fields = set(PretradeExplanation.model_fields)
    assert fields == {"summary", "points"}
    assert SPEC.output_schema is PretradeExplanation
    for stale in ("proceed_recommendation", "BULLISH", "BEARISH", "verdict", "confidence"):
        assert stale not in SYSTEM_PROMPT


def test_prompt_carries_numbers_as_data() -> None:
    p = build_pretrade_prompt(FACTS)
    assert '<data source="base_rate_card">' in p
    assert "29/47 lần" in p and '"n_episodes": 47' in p
    assert "Lệnh nhà đầu tư đang xem xét: BUY" in p


def test_problems_detect_forecast_recommendation_and_length() -> None:
    assert explanation_problems(GOOD) == []
    assert explanation_problems(FORECAST)
    assert explanation_problems(RECOMMEND)
    long = PretradeExplanation(summary="Câu một. Câu hai. Câu ba.", points=[])
    assert any("2 câu" in p for p in explanation_problems(long))


@pytest.mark.asyncio
async def test_valid_answer_is_returned_without_retry_or_cache() -> None:
    client = FakeClient(GOOD)
    out = await PreTradeAgent(client).explain(FACTS)  # type: ignore[arg-type]
    assert out == GOOD
    assert len(client.calls) == 1
    assert client.calls[0]["response_schema"] is PretradeExplanation
    assert "cache_ttl" not in client.calls[0]  # never cache pretrade


@pytest.mark.asyncio
async def test_forecast_is_retried_once_with_stricter_prompt() -> None:
    client = FakeClient(FORECAST, GOOD)
    out = await PreTradeAgent(client).explain(FACTS)  # type: ignore[arg-type]
    assert out == GOOD
    assert len(client.calls) == 2
    strict_head = STRICT_RETRY_RULE.split("\n", 1)[0]
    assert strict_head not in client.calls[0]["system_prompt"]
    assert strict_head in client.calls[1]["system_prompt"]


@pytest.mark.asyncio
async def test_forecast_twice_is_dropped() -> None:
    client = FakeClient(FORECAST, RECOMMEND)
    assert await PreTradeAgent(client).explain(FACTS) is None  # type: ignore[arg-type]
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_transport_error_propagates() -> None:
    client = FakeClient(TimeoutError("slow"))
    with pytest.raises(TimeoutError):
        await PreTradeAgent(client).explain(FACTS)  # type: ignore[arg-type]


def test_legacy_output_accepts_card() -> None:
    out = PreTradeCheckOutput(
        ticker="FPT",
        intended_action="BUY",
        alignment="NEUTRAL",
        verdict="NEUTRAL",
        confidence=0.0,
        proceed_recommendation=True,
        risk_summary="",
        summary="s",
        base_rate_card={"ticker": "FPT"},
    )
    assert out.base_rate_card == {"ticker": "FPT"}
