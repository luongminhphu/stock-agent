"""PR 3B — POST /api/v2/explain and POST /api/v2/glossary/suggestions (AI drafts)."""

from __future__ import annotations

from typing import Any

from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.ai.agents.explain_numbers import NUMBERS_JSON_MAX, ExplainNumbersAgent
from src.ai.agents.glossary_suggest import GlossarySuggestAgent, GlossarySuggestion
from src.ai.client import AIBudgetExceeded
from src.api.routes.v2_explain import get_explain_agent
from src.api.routes.v2_glossary import get_suggest_agent
from src.glossary.service import GlossaryService
from src.platform.config import settings
from src.platform.db import AsyncSessionLocal

NUMBERS = {"win": 7, "n": 11, "period": "01/2016–11/2026"}
GOOD_TEXT = "7/11 lần trước trong giai đoạn 01/2016–11/2026 có lãi sau 20 phiên."
DRAFT = GlossarySuggestion(
    definition="Free float là số cổ phiếu được tự do mua bán trên sàn.",
    example="Công ty có 100 triệu cổ, cổ đông lớn giữ 70 triệu thì Free float là 30 triệu cổ.",
    why="Free float nhỏ thì giá dễ biến động mạnh.",
    level="chuyen_sau",
)


class FakeChat:
    """Stands in for AIClient.chat; answers in order."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    async def chat(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return kwargs["response_schema"].model_validate(answer)


def _use_explain(app: Any, fake: FakeChat | None) -> None:
    agent = None if fake is None else ExplainNumbersAgent(fake)  # type: ignore[arg-type]
    app.dependency_overrides[get_explain_agent] = lambda: agent


def _use_suggest(app: Any, fake: FakeChat | None) -> None:
    agent = None if fake is None else GlossarySuggestAgent(fake)  # type: ignore[arg-type]
    app.dependency_overrides[get_suggest_agent] = lambda: agent


# ── /explain ────────────────────────────────────────────────────────────────


async def test_explain_shape_and_saved_level(app, client) -> None:  # type: ignore[no-untyped-def]
    fake = FakeChat({"text": GOOD_TEXT}, {"text": GOOD_TEXT})
    _use_explain(app, fake)
    r = await client.post("/api/v2/explain", json={"kind": "baserate", "numbers": NUMBERS})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"data", "meta"}
    assert body["data"] == {"text": GOOD_TEXT, "source": "ai", "label": "AI diễn giải số liệu"}
    assert "Cấp độ: Cơ bản" in fake.calls[0]["system_prompt"]  # default level

    await client.put("/api/v2/settings/level", json={"level": "chuyen_sau"})
    await client.post("/api/v2/explain", json={"kind": "baserate", "numbers": NUMBERS})
    assert "Cấp độ: Chuyên sâu" in fake.calls[1]["system_prompt"]


async def test_explain_explicit_level_wins(app, client) -> None:  # type: ignore[no-untyped-def]
    fake = FakeChat({"text": GOOD_TEXT})
    _use_explain(app, fake)
    payload = {"kind": "nav_chart", "numbers": NUMBERS, "level": "chuyen_sau"}
    assert (await client.post("/api/v2/explain", json=payload)).status_code == 200
    assert "Cấp độ: Chuyên sâu" in fake.calls[0]["system_prompt"]


async def test_explain_forecast_twice_is_null(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_explain(app, FakeChat({"text": "Giá sẽ tăng."}, {"text": "Giá sẽ tăng tiếp."}))
    r = await client.post("/api/v2/explain", json={"kind": "drawdown", "numbers": NUMBERS})
    assert r.status_code == 200
    assert r.json()["data"] == {"text": None, "source": "none", "label": "AI diễn giải số liệu"}


async def test_explain_ai_off_or_failing_is_null(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_explain(app, None)
    r = await client.post("/api/v2/explain", json={"kind": "x", "numbers": NUMBERS})
    assert r.status_code == 200 and r.json()["data"]["text"] is None

    _use_explain(app, FakeChat(AIBudgetExceeded("secret-budget-detail")))
    r = await client.post("/api/v2/explain", json={"kind": "x", "numbers": NUMBERS})
    assert r.status_code == 200 and r.json()["data"]["source"] == "none"
    assert "secret-budget-detail" not in r.text


async def test_explain_without_bootstrap_degrades(client) -> None:  # type: ignore[no-untyped-def]
    # No override: bootstrap() has not run, so there is no AIClient -> text null.
    r = await client.post("/api/v2/explain", json={"kind": "x", "numbers": NUMBERS})
    assert r.status_code == 200 and r.json()["data"]["text"] is None


async def test_explain_validation_and_size_caps(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_explain(app, FakeChat())
    for bad in (
        {"kind": "", "numbers": NUMBERS},
        {"kind": "x" * 41, "numbers": NUMBERS},
        {"kind": "bad kind<", "numbers": NUMBERS},
        {"kind": "x", "numbers": {}},
        {"kind": "x", "numbers": [1, 2]},
        {"kind": "x", "numbers": NUMBERS, "level": "expert"},
        {"kind": "x", "numbers": NUMBERS, "extra": 1},
        {"kind": "x", "numbers": {"a": "y" * (NUMBERS_JSON_MAX - 5)}},
    ):
        r = await client.post("/api/v2/explain", json=bad)
        assert r.status_code == 422, bad
    huge = {"kind": "x", "numbers": {"a": "y" * (NUMBERS_JSON_MAX * 2)}}
    r = await client.post("/api/v2/explain", json=huge)
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "PAYLOAD_TOO_LARGE"


# ── /glossary/suggestions ───────────────────────────────────────────────────


async def test_suggestion_lands_pending_never_approved(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_suggest(app, FakeChat(DRAFT.model_dump()))
    r = await client.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["status"] == "pending" and data["label"] == "AI giải thích"
    assert data["source"] == "ai" and data["level"] == "chuyen_sau"
    assert data["definition"] == DRAFT.definition and data["reviewed_at"] is None
    # Not visible as a term until the owner approves it.
    assert (await client.get("/api/v2/glossary/free float")).status_code == 404
    async with AsyncSessionLocal() as s:
        rows = await GlossaryService(s).list_suggestions(None)
    assert [row.status for row in rows] == ["pending"]


async def test_suggestion_409_for_existing_term(app, client) -> None:  # type: ignore[no-untyped-def]
    fake = FakeChat(DRAFT.model_dump())
    _use_suggest(app, fake)
    r = await client.post("/api/v2/glossary/suggestions", json={"term": "cắt lỗ"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "TERM_DUPLICATE"
    assert fake.calls == []  # no paid AI call for a known term

    assert (
        await client.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
    ).status_code == 201
    _use_suggest(app, FakeChat(DRAFT.model_dump()))
    again = await client.post("/api/v2/glossary/suggestions", json={"term": "free float"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "TERM_DUPLICATE"


async def test_suggestion_503_hidden(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_suggest(app, None)
    r = await client.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "AI_UNAVAILABLE"

    _use_suggest(app, FakeChat(RuntimeError("upstream said: secret-key-123")))
    r = await client.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
    assert r.status_code == 503 and "secret-key" not in r.text
    assert r.json()["detail"]["message"].startswith("AI chưa soạn được")

    forecast = {**DRAFT.model_dump(), "why": "Giá sẽ tăng."}
    _use_suggest(app, FakeChat(forecast, forecast))
    r = await client.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
    assert r.status_code == 503
    async with AsyncSessionLocal() as s:
        assert await GlossaryService(s).list_suggestions(None) == []


async def test_suggestion_validation(app, client) -> None:  # type: ignore[no-untyped-def]
    _use_suggest(app, FakeChat())
    for bad in ({"term": ""}, {"term": "x" * 81}, {"term": "x", "definition": "y."}, {}):
        r = await client.post("/api/v2/glossary/suggestions", json=bad)
        assert r.status_code == 422, bad


async def test_requires_credentials_when_exposed(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    fake = FakeChat()
    _use_explain(app, fake)
    _use_suggest(app, fake)
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        r = await remote.post("/api/v2/explain", json={"kind": "x", "numbers": NUMBERS})
        assert r.status_code == 401
        r = await remote.post("/api/v2/glossary/suggestions", json={"term": "Free float"})
        assert r.status_code == 401
    assert fake.calls == []
