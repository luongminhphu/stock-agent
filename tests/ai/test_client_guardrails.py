"""AIClient guardrails: Retry-After, no retry on timeout, circuit breaker, budget, cache."""

from __future__ import annotations

import httpx
import pytest
from pydantic import BaseModel

import src.ai.client as client_mod
from src.ai.client import (
    AIBudgetExceeded,
    AICircuitOpenError,
    AIClient,
    AIRateLimitError,
    AITimeoutError,
)

OK_BODY = {
    "choices": [{"message": {"content": '{"answer": "ok"}'}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
}


class Out(BaseModel):
    answer: str


def _client(handler, **kw) -> AIClient:
    c = AIClient("pplx-test", **kw)
    c._http = httpx.AsyncClient(base_url="https://x", transport=httpx.MockTransport(handler))
    return c


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    # tenacity sleeps between attempts; keep tests instant.
    monkeypatch.setattr(client_mod.AIClient.chat_completion.retry, "sleep", lambda _s: _noop())


async def _noop():
    return None


async def test_chat_parses_and_counts_tokens():
    c = _client(lambda req: httpx.Response(200, json=OK_BODY))
    assert (await c.chat("s", "u", Out)).answer == "ok"
    assert c.usage_today()["calls"] == 1 and c.usage_today()["tokens"] == 15


async def test_rate_limit_retries_once_using_retry_after():
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "3"})
        return httpx.Response(200, json=OK_BODY)

    c = _client(handler)
    waits = []
    state_wait = client_mod._wait_retry_after

    class _S:
        outcome = type("O", (), {"exception": lambda self: AIRateLimitError("x", retry_after=3)})()
        attempt_number = 1

    waits.append(state_wait(_S()))
    assert waits == [3.0]
    assert (await c.chat("s", "u", Out)).answer == "ok"
    assert len(calls) == 2


async def test_timeout_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=req)

    c = _client(handler)
    with pytest.raises(AITimeoutError):
        await c.chat("s", "u", Out)
    assert len(calls) == 1  # retrying a timed-out POST could bill twice


async def test_circuit_opens_after_consecutive_failures():
    c = _client(lambda req: httpx.Response(503), circuit_failures=2, circuit_cooldown_s=60)
    with pytest.raises(client_mod.AIUnavailableError):
        await c.chat("s", "u", Out)  # 2 attempts → 2 failures → circuit opens
    with pytest.raises(AICircuitOpenError):
        await c.chat("s", "u", Out)


async def test_daily_call_budget():
    c = _client(lambda req: httpx.Response(200, json=OK_BODY), daily_budget_calls=1)
    await c.chat("s", "u", Out)
    with pytest.raises(AIBudgetExceeded):
        await c.chat("s", "u2", Out)


async def test_opt_in_cache_skips_second_call():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=OK_BODY)

    c = _client(handler)
    await c.chat("s", "u", Out, cache_ttl=60)
    await c.chat("s", "u", Out, cache_ttl=60)
    await c.chat("s", "u", Out)  # no cache_ttl → always calls
    assert len(calls) == 2


async def test_error_body_is_truncated():
    c = _client(lambda req: httpx.Response(400, text="x" * 5000))
    with pytest.raises(client_mod.AIError) as ei:
        await c.chat("s", "u", Out)
    assert len(str(ei.value)) < 400
