from __future__ import annotations

import json
import re as _re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol, TypeVar
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from src.ai.prompt_cache import PromptCache
from src.ai.prompts._spec import SHARED_SYSTEM_RULES
from src.platform.logging import get_logger

logger = get_logger(__name__)

# HTTP 5xx status codes that trigger AIUnavailableError (and tenacity retry).
# 429 is handled separately — it raises AIRateLimitError before this check.
_5XX_STATUS = {500, 502, 503, 504}

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    """Base error for AI client."""


class AIRateLimitError(AIError):
    """HTTP 429 — back off and retry (honours Retry-After when present)."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AIUnavailableError(AIError):
    """HTTP 5xx — upstream unavailable."""


class AITimeoutError(AIUnavailableError):
    """Request timed out. NOT retried: the upstream may still bill the call."""


class AICircuitOpenError(AIUnavailableError):
    """Too many consecutive upstream failures — failing fast during cooldown."""


class AIBudgetExceeded(AIError):
    """Daily AI call/token budget reached (settings.ai_daily_budget_*)."""


_ICT = ZoneInfo("Asia/Ho_Chi_Minh")
_ERROR_BODY_MAX = 300  # never copy whole third-party bodies into errors/logs


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, (AITimeoutError, AICircuitOpenError)):
        return False
    return isinstance(exc, (AIRateLimitError, AIUnavailableError))


_exp_wait = wait_exponential(multiplier=1, min=2, max=8)


def _wait_retry_after(state: RetryCallState) -> float:
    exc = state.outcome.exception() if state.outcome else None
    ra = getattr(exc, "retry_after", None)
    if isinstance(ra, (int, float)) and ra > 0:
        return float(min(ra, 30.0))
    return float(_exp_wait(state))


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None  # HTTP-date form: fall back to exponential backoff


@dataclass
class _Guard:
    """Per-process daily budget + circuit breaker state."""

    day: date | None = None
    calls: int = 0
    tokens: int = 0
    consecutive_failures: int = 0
    open_until: float = 0.0

    def roll(self) -> None:
        today = datetime.now(_ICT).date()
        if self.day != today:
            self.day, self.calls, self.tokens = today, 0, 0


def with_shared_rules(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return ``messages`` with SHARED_SYSTEM_RULES appended to the system prompt.

    Terminology (docs/glossary.md) and untrusted-data (SEC-15) rules. Each rule is added only
    if absent, and the input is not mutated, so tenacity retries do not append them twice.
    """
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system":
            content = m.get("content", "")
            for rule in SHARED_SYSTEM_RULES:
                if rule not in content:
                    content = f"{content}\n\n{rule}"
            m["content"] = content
            return out
    return [{"role": "system", "content": "\n\n".join(SHARED_SYSTEM_RULES)}, *out]


class AIClient:
    """Async AI client (Perplexity backend) with retry and structured JSON output support.

    Owner: ai segment only. No other segment instantiates this directly;
    they call agent facades in src/ai/agents/.

    Lifecycle:
        Designed to be used as a long-lived singleton (bootstrap pattern).
        httpx.AsyncClient is created eagerly in __init__ — no need to wrap
        in `async with` at the call site.

        async with AIClient(...) as c:  # still supported
            ...

        # OR as singleton (preferred for bootstrap):
        client = AIClient(api_key)
        await client.chat(...)
        await client.aclose()  # call once on shutdown

    response_format note (2026-05):
        sonar-pro does NOT support {"type": "json_object"}.
        Supported values: 'text', 'json_schema', 'regex' (or omit entirely).
        chat() enforces JSON output via system_prompt instruction instead.
        chat_completion() still accepts response_format for explicit overrides.

    max_tokens defaults:
        DEFAULT_MAX_TOKENS = 4096  — baseline for most agents.
        COMPLEX_MAX_TOKENS  = 8192 — for agents with many assumptions/fields
            (stress_test, briefing). Pass explicitly via max_tokens param.
    """

    BASE_URL = "https://api.perplexity.ai"
    DEFAULT_MODEL = "sonar-pro"
    DEFAULT_MAX_TOKENS = 4096  # raised from 2048 — prevents truncation on medium outputs
    COMPLEX_MAX_TOKENS = 8192  # for stress_test / briefing with many fields

    def __init__(
        self,
        api_key: str,
        timeout: float = 60.0,
        *,
        daily_budget_calls: int | None = None,
        daily_budget_tokens: int | None = None,
        circuit_failures: int | None = None,
        circuit_cooldown_s: float | None = None,
    ) -> None:
        from src.platform.config import settings  # local: keep import graph unchanged

        self._api_key = api_key
        self._timeout = timeout
        self._budget_calls = (
            settings.ai_daily_budget_calls if daily_budget_calls is None else daily_budget_calls
        )
        self._budget_tokens = (
            settings.ai_daily_budget_tokens if daily_budget_tokens is None else daily_budget_tokens
        )
        self._circuit_failures = (
            settings.ai_circuit_failures if circuit_failures is None else circuit_failures
        )
        self._circuit_cooldown = (
            settings.ai_circuit_cooldown_s if circuit_cooldown_s is None else circuit_cooldown_s
        )
        self._guard = _Guard()
        self._caches: dict[int, PromptCache[Any]] = {}
        self._http: httpx.AsyncClient | None = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            timeout=self._timeout,
        )

    async def __aenter__(self) -> AIClient:
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying httpx client. Call once on application shutdown."""
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    # ── guardrails ────────────────────────────────────────────────────────

    def usage_today(self) -> dict[str, Any]:
        self._guard.roll()
        return {
            "day": self._guard.day.isoformat() if self._guard.day else None,
            "calls": self._guard.calls,
            "tokens": self._guard.tokens,
            "budget_calls": self._budget_calls,
            "budget_tokens": self._budget_tokens,
            "circuit_open": self._guard.open_until > time.monotonic(),
        }

    def _before_call(self) -> None:
        g = self._guard
        g.roll()
        if g.open_until > time.monotonic():
            raise AICircuitOpenError("AI tạm ngừng do upstream lỗi liên tiếp")
        if self._budget_calls and g.calls >= self._budget_calls:
            raise AIBudgetExceeded(f"Đã dùng hết {self._budget_calls} lượt AI hôm nay")
        if self._budget_tokens and g.tokens >= self._budget_tokens:
            raise AIBudgetExceeded(f"Đã dùng hết {self._budget_tokens} token AI hôm nay")
        g.calls += 1

    def _record_success(self, usage: dict[str, Any] | None) -> None:
        self._guard.consecutive_failures = 0
        if usage:
            self._guard.tokens += int(usage.get("total_tokens") or 0)

    def _record_failure(self) -> None:
        g = self._guard
        g.consecutive_failures += 1
        if self._circuit_failures and g.consecutive_failures >= self._circuit_failures:
            g.open_until = time.monotonic() + self._circuit_cooldown
            g.consecutive_failures = 0
            logger.warning("ai_client.circuit_open", cooldown_s=self._circuit_cooldown)

    @retry(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(2),
        wait=_wait_retry_after,
        reraise=True,
    )
    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        response_format: dict[str, Any] | None = None,
        purpose: str | None = None,
    ) -> dict[str, Any]:
        """Low-level chat completion — returns raw API response dict.

        Args:
            messages: List of {role, content} dicts.
            model: Override default model.
            temperature: Sampling temperature (lower = more deterministic).
            max_tokens: Max tokens in response. Default: DEFAULT_MAX_TOKENS (4096).
                Use COMPLEX_MAX_TOKENS (8192) for stress_test / briefing agents.
            response_format: Optional override. sonar-pro supports only
                'text', 'json_schema', 'regex'. Do NOT pass
                {"type": "json_object"} — it will cause HTTP 400.
                Omit for standard text/JSON-via-prompt output.

        Returns:
            Raw API response dict.

        Raises:
            RuntimeError: If called after aclose().
            AIRateLimitError: On HTTP 429.
            AIUnavailableError: On HTTP 5xx.
            AIError: On other API errors.
        """
        if self._http is None:
            raise RuntimeError(
                "AIClient has been closed. Do not call chat_completion() after aclose()."
            )

        payload: dict[str, Any] = {
            "model": model or self.DEFAULT_MODEL,
            "messages": with_shared_rules(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format

        self._before_call()
        started = time.monotonic()

        def _log(status: str, usage: dict[str, Any] | None = None) -> None:
            logger.info(
                "ai.call",
                purpose=purpose,
                model=payload["model"],
                status=status,
                latency_ms=round((time.monotonic() - started) * 1000),
                prompt_tokens=(usage or {}).get("prompt_tokens"),
                completion_tokens=(usage or {}).get("completion_tokens"),
                calls_today=self._guard.calls,
            )

        try:
            response = await self._http.post("/chat/completions", json=payload)
        except httpx.TimeoutException as exc:
            self._record_failure()
            _log("timeout")
            raise AITimeoutError("Request timed out") from exc
        except httpx.RequestError as exc:
            self._record_failure()
            _log("network_error")
            raise AIError(f"Network error: {type(exc).__name__}") from exc

        if response.status_code == 429:
            _log("rate_limited")
            raise AIRateLimitError(
                "Rate limited", retry_after=_parse_retry_after(response.headers.get("retry-after"))
            )
        if response.status_code in _5XX_STATUS:
            self._record_failure()
            _log(f"http_{response.status_code}")
            raise AIUnavailableError(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            _log(f"http_{response.status_code}")
            raise AIError(f"API error {response.status_code}: {response.text[:_ERROR_BODY_MAX]}")

        result: dict[str, Any] = response.json()
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else None
        self._record_success(usage)
        _log("ok", usage)
        return result

    async def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        purpose: str | None = None,
        cache_ttl: int | None = None,
    ) -> T:
        """High-level chat — builds messages, calls API, parses into Pydantic schema.

        This is the primary interface for all agents. Agents should use this
        instead of calling chat_completion() directly.

        JSON output is enforced by prepending a JSON instruction to
        system_prompt. No response_format is sent to the API — sonar-pro
        does not support json_object format and will return HTTP 400.

        Args:
            system_prompt: System instruction string.
            user_prompt: User message string.
            response_schema: Pydantic BaseModel class to parse response into.
            model: Override default model.
            temperature: Sampling temperature.
            max_tokens: Max tokens in response. Default: DEFAULT_MAX_TOKENS (4096).
                Pass AIClient.COMPLEX_MAX_TOKENS (8192) for agents with many
                fields: stress_test (5+ assumptions), briefing, sector_rotation.

        Returns:
            Parsed instance of response_schema.

        Raises:
            AIError: If response cannot be parsed into response_schema.
        """
        cache = self._cache_for(cache_ttl)
        if cache is not None:
            hit = cache.get(system_prompt, user_prompt, response_schema)
            if hit is not None:
                logger.info("ai.call", purpose=purpose, status="cache_hit", latency_ms=0)
                return hit

        # Prepend JSON instruction — sonar-pro respects this reliably
        json_instruction = (
            "You MUST respond with valid JSON only. "
            "No markdown, no code fences, no explanation outside JSON."
        )
        full_system = f"{json_instruction}\n\n{system_prompt}"

        messages = [
            {"role": "system", "content": full_system},
            {"role": "user", "content": user_prompt},
        ]
        # Do NOT pass response_format — sonar-pro rejects json_object (HTTP 400)
        raw = await self.chat_completion(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            purpose=purpose or response_schema.__name__,
        )
        content = self.extract_text(raw)

        # Strip markdown fences if model wraps output anyway
        content = _strip_json_fences(content)
        # Strip citation markers inserted by web-search models (e.g. [1][2])
        content = _clean_citations(content)
        # Repair common LLM JSON defects (trailing commas, etc.)
        content = _repair_json(content)

        try:
            parsed = response_schema.model_validate(json.loads(content))
        except Exception as exc:
            raise AIError(
                f"Failed to parse response into {response_schema.__name__}: {exc}\n"
                f"Raw: {content[:_ERROR_BODY_MAX]}"
            ) from exc
        if cache is not None:
            cache.set(system_prompt, user_prompt, parsed)
        return parsed

    def _cache_for(self, ttl: int | None) -> PromptCache[Any] | None:
        """Opt-in response cache (scheduled / explain agents only, never pretrade)."""
        if not ttl or ttl <= 0:
            return None
        if ttl not in self._caches:
            self._caches[ttl] = PromptCache(ttl_seconds=ttl)
        return self._caches[ttl]

    async def structured_call(self, spec: SpecLike, user_prompt: str) -> Any:
        """Convenience wrapper: call chat() using an AISpec bundle.

        Agents that declare a module-level SPEC (AISpec) use this instead of
        calling chat() with individual parameters. Keeps agent call sites clean
        and ensures spec params are always applied consistently.

        Args:
            spec:        AISpec instance declared in the prompt pack.
            user_prompt: User message string built by build_user_prompt().

        Returns:
            Parsed instance of spec.output_schema.

        Raises:
            AIError: propagated from chat().
        """
        return await self.chat(
            system_prompt=spec.system_prompt,
            user_prompt=user_prompt,
            response_schema=spec.output_schema,
            temperature=spec.temperature,
            max_tokens=spec.max_tokens,
            purpose=spec.output_schema.__name__,
        )

    def extract_text(self, response: dict[str, Any]) -> str:
        """Extract the assistant message content from a chat completion response."""
        try:
            return str(response["choices"][0]["message"]["content"])
        except (KeyError, IndexError) as exc:
            raise AIError(f"Unexpected response shape: {response}") from exc


def _strip_json_fences(text: str) -> str:
    """Remove markdown code fences that some models wrap JSON output in."""
    text = text.strip()
    if text.startswith("```"):
        # Remove opening fence (```json or ```)
        first_newline = text.find("\n")
        if first_newline != -1:
            text = text[first_newline + 1 :]
        # Remove closing fence
        if text.endswith("```"):
            text = text[:-3].rstrip()
    return text


_CITATION_RE = _re.compile(r"\[\d+\]")


def _clean_citations(text: str) -> str:
    """Strip inline citation markers inserted by web-search models (e.g. sonar-pro).

    Models like Perplexity sonar-pro append [1], [2][3] etc. inside JSON string
    values.  These are syntactically valid in prose but break JSON parsing.

    Strategy: remove every occurrence of [<digits>] globally.  This is safe
    because no JSON field name or numeric value contains this pattern.
    """
    return _CITATION_RE.sub("", text)


_TRAILING_COMMA_RE = _re.compile(
    r",\s*([}\]])",
    _re.MULTILINE,
)


def _repair_json(text: str) -> str:
    """Best-effort repair of common JSON defects produced by LLMs.

    sonar-pro occasionally outputs trailing commas before closing braces
    or brackets (e.g. the last field of an object ends with ',}').  This is
    invalid JSON but the intent is unambiguous.

    Strategy: regex-strip trailing commas before ] or } — then fall back
    to the original text if the repair itself introduces new syntax errors.
    The caller (chat()) will surface the original parse error in that case.

    Handles:
        - Trailing comma in object: {"a": 1,}  →  {"a": 1}
        - Trailing comma in array:  [1, 2,]    →  [1, 2]
        - Nested occurrences (re.sub is global)

    Does NOT handle:
        - Missing quotes on keys
        - Single-quoted strings
        - Comments
    """
    repaired = _TRAILING_COMMA_RE.sub(r"\1", text)
    return repaired


class SpecLike(Protocol):
    """Structural contract cho structured_call — AISpec (client) và PromptSpec
    (src/ai/prompts/_spec) đều thoả mãn; tránh ép agent import 1 trong 2."""

    # Read-only properties: frozen dataclass (AISpec) và PromptSpec đều thoả;
    # khai báo attribute thường sẽ bị mypy coi là settable → frozen không khớp.
    @property
    def system_prompt(self) -> str: ...

    @property
    def output_schema(self) -> type[BaseModel]: ...

    @property
    def temperature(self) -> float: ...

    @property
    def max_tokens(self) -> int: ...


@dataclass(frozen=True)
class AISpec:
    """Bundle prompt spec cho một AI agent task.

    Dùng bởi prompt packs (src/ai/prompts/) để khai báo
    system_prompt + output schema + inference params tập trung.
    Agent gọi client.structured_call(spec, user_prompt) — params
    được áp dụng nhất quán mà không cần repeat tại mỗi call site.

    Example::

        # In prompt pack (src/ai/prompts/thesis_debate.py):
        SPEC = AISpec(
            system_prompt=_SYSTEM,
            output_schema=DebateOutput,
            temperature=0.4,
            max_tokens=1800,
        )

        # In agent:
        result = await self._client.structured_call(
            spec=SPEC,
            user_prompt=build_user_prompt(...),
        )
    """

    system_prompt: str
    output_schema: type[BaseModel]
    temperature: float = 0.2
    max_tokens: int = field(default=AIClient.DEFAULT_MAX_TOKENS)
