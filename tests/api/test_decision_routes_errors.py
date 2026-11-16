"""Decision routes: replay is a POST; domain refusals map to Vietnamese 4xx, AI down → 503."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.ai.client import AIUnavailableError
from src.api.routes import decisions as routes
from src.thesis.decision_service import DecisionNotFoundError


def _svc(**kw):  # type: ignore[no-untyped-def]
    svc = AsyncMock()
    for k, v in kw.items():
        getattr(svc, k).side_effect = v
    return svc


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("err", "code", "text"),
    [
        (DecisionNotFoundError("x"), 404, "Không tìm thấy quyết định."),
        (ValueError("Cannot evaluate outcome for decision #1 (internal)"), 422, "chưa chấm được"),
    ],
)
async def test_evaluate_errors(app, auth_client, err, code, text):  # type: ignore[no-untyped-def]
    app.dependency_overrides[routes.get_decision_service] = lambda: _svc(evaluate_outcome=err)
    r = await auth_client.post("/api/v1/decisions/1/evaluate")
    assert r.status_code == code
    assert text in r.json()["detail"]
    assert "internal" not in r.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("err", "code"),
    [
        (DecisionNotFoundError("x"), 404),
        (ValueError("not evaluated"), 409),
        (AIUnavailableError("down"), 503),
    ],
)
async def test_replay_is_post_and_maps_errors(app, auth_client, err, code):  # type: ignore[no-untyped-def]
    app.dependency_overrides[routes.get_decision_service] = lambda: _svc(replay_decision=err)
    r = await auth_client.post("/api/v1/decisions/1/replay")
    assert r.status_code == code
