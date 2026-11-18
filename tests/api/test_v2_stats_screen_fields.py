"""/api/v2: brief extremes on Today, decision_stats on Plans, invalidation-rule endpoints."""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.ai.schemas.briefing import BriefOutput
from src.platform.config import settings
from src.stats.conditions import ReturnOver
from src.stats.invalidation import InvalidationRule
from tests.thesis.stats_fakes import stats_service

LINE = (
    "VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 "
    "ở mức này hoặc thấp hơn (≤P5)."
)
ALWAYS = InvalidationRule(
    label="Lợi nhuận 1 phiên từ −100%",
    condition=ReturnOver(lookback=1, op="gte", threshold=-1.0),
).model_dump(mode="json")


async def _snapshot(user_id: str, content: dict[str, Any]) -> None:
    from src.briefing.models import BriefSnapshot
    from src.platform.db import AsyncSessionLocal

    async with AsyncSessionLocal() as s:
        s.add(BriefSnapshot(user_id=user_id, phase="eod", content=json.dumps(content)))
        await s.commit()


# ── today ────────────────────────────────────────────────────────────────────


@pytest.fixture()
def brief_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the brief panel touches the DB: SQLite's single StaticPool connection cannot
    run the screen's concurrent per-panel sessions (savepoints collide); Postgres can."""
    from src.readmodel.today_screen import TodayScreenQuery

    async def none(self: Any, *a: Any) -> Any:
        return None

    for name in ("_attention", "_plans", "_decisions"):
        monkeypatch.setattr(TodayScreenQuery, name, none)


async def test_today_screen_exposes_extremes_without_sentiment(
    app, bootstrapped_client, brief_only
) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    user = "u-today-extremes"
    app.dependency_overrides[get_current_user_id] = lambda: user
    await _snapshot(
        user,
        # Exactly what BriefingService stores: the full BriefOutput JSON.
        BriefOutput(headline="1/12 chỉ số đang ở mức cực đoan", extremes=[LINE]).model_dump(
            mode="json"
        ),
    )
    r = await bootstrapped_client.get("/api/v2/screens/today", params={"phase": "eod"})
    assert r.status_code == 200, r.text
    brief = r.json()["data"]["brief"]
    assert brief["format"] == "extremes" and brief["sentiment"] is None
    assert brief["summary_source"] == "rules"
    assert brief["extremes"] == [
        {
            "line": LINE,
            "ticker": "VNINDEX",
            "metric": "VN-Index lợi nhuận 20 phiên",
            "value": "−8,5%",
            "side": "low",
            "band": "≤P5",
            "frequency": "chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này hoặc thấp hơn",
            "n": 2450,
            "period": "từ 01/2016 đến 11/2026",
        }
    ]

    v1 = await bootstrapped_client.get("/api/v1/briefing/latest", params={"phase": "eod"})
    assert v1.status_code == 200
    assert v1.json()["sentiment"] is None and v1.json()["extremes"] == [LINE]


async def test_today_screen_legacy_snapshot_keeps_sentiment(
    app, bootstrapped_client, brief_only
) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    user = "u-today-legacy"
    app.dependency_overrides[get_current_user_id] = lambda: user
    await _snapshot(user, {"headline": "Cũ", "sentiment": "BULLISH", "summary": "x"})
    r = await bootstrapped_client.get("/api/v2/screens/today", params={"phase": "eod"})
    brief = r.json()["data"]["brief"]
    assert brief["format"] == "legacy" and brief["sentiment"] == "BULLISH"
    assert brief["extremes"] == []


# ── plans ────────────────────────────────────────────────────────────────────


async def test_plans_screen_has_decision_stats(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-plans-stats"
    r = await bootstrapped_client.get("/api/v2/screens/plans")
    assert r.status_code == 200, r.text
    ds = r.json()["data"]["decision_stats"]
    assert ds["available"] is False and ds["n"] == 0 and ds["benchmarks"] == []
    assert ds["summary"] and ds["period"] is None


async def test_plans_screen_without_stats_service_has_no_decision_stats(app, client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id, get_optional_stats_service

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-plans-nostats"
    app.dependency_overrides[get_optional_stats_service] = lambda: None
    r = await client.get("/api/v2/screens/plans")
    assert r.status_code == 200
    assert r.json()["data"]["decision_stats"] is None


# ── invalidation rules ───────────────────────────────────────────────────────


async def _create(client: Any, ticker: str = "FPT") -> int:
    r = await client.post(
        "/api/v1/thesis",
        json={
            "ticker": ticker,
            "title": "Kế hoạch",
            "entry_price": 100000,
            "target_price": 120000,
            "stop_loss": 90000,
        },
    )
    assert r.status_code in (200, 201), r.text
    return int(r.json()["id"])


async def test_put_rules_stores_and_ticker_screen_evaluates(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import (
        get_baserate_service,
        get_ohlcv_service,
        get_optional_stats_service,
        get_quote_service,
    )

    tid = await _create(bootstrapped_client)
    r = await bootstrapped_client.put(
        f"/api/v2/theses/{tid}/invalidation-rules", json={"rules": [ALWAYS]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"] == {
        "thesis_id": tid,
        "ticker": "FPT",
        "rules": [{"label": ALWAYS["label"], "condition": ALWAYS["condition"]}],
    }

    class Empty:
        async def get_quote(self, t: str) -> None:
            return None

        async def analyze(self, t: str) -> None:
            return None

        async def get_latest_candles(self, t: str, n: int) -> list[Any]:
            return []

    for dep in (get_quote_service, get_baserate_service, get_ohlcv_service):
        app.dependency_overrides[dep] = Empty
    app.dependency_overrides[get_optional_stats_service] = stats_service
    t = await bootstrapped_client.get("/api/v2/screens/ticker/FPT")
    assert t.status_code == 200, t.text
    plan = t.json()["data"]["plan"]
    assert plan["invalidation_rules"][0]["label"] == ALWAYS["label"]
    assert [c["status"] for c in plan["invalidation"]] == ["triggered"]

    plans = await bootstrapped_client.get("/api/v2/screens/plans")
    row = plans.json()["data"]["plans"][0]
    assert row["invalidation_rules"] == plan["invalidation_rules"]
    assert row["invalidation"] is None

    d = await bootstrapped_client.delete(f"/api/v2/theses/{tid}/invalidation-rules")
    assert d.status_code == 204
    t = await bootstrapped_client.get("/api/v2/screens/ticker/FPT")
    assert t.json()["data"]["plan"]["invalidation_rules"] == []


async def test_put_rules_rejects_free_text_with_vietnamese_422(bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    tid = await _create(bootstrapped_client)
    secret = "secret-token-123 FPT sẽ tăng"
    r = await bootstrapped_client.put(
        f"/api/v2/theses/{tid}/invalidation-rules", json={"rules": [ALWAYS, secret]}
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "INVALID_RULE"
    assert detail["message"].startswith("Điều kiện thứ 2 không phải điều kiện định lượng")
    assert "secret-token" not in r.text

    too_many = [
        InvalidationRule(
            label=f"Lợi nhuận {i} phiên từ −100%",
            condition=ReturnOver(lookback=i, op="gte", threshold=-1.0),
        ).model_dump(mode="json")
        for i in range(1, 12)
    ]
    r = await bootstrapped_client.put(
        f"/api/v2/theses/{tid}/invalidation-rules", json={"rules": too_many}
    )
    assert r.status_code == 422 and r.json()["detail"]["message"].startswith("Tối đa 10")


async def test_put_rules_body_is_strict(bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    tid = await _create(bootstrapped_client)
    url = f"/api/v2/theses/{tid}/invalidation-rules"
    assert (await bootstrapped_client.put(url, json={"rules": [], "x": 1})).status_code == 422
    assert (await bootstrapped_client.put(url, json={})).status_code == 422
    assert (await bootstrapped_client.put(url, json={"rules": [{}] * 51})).status_code == 422


async def test_put_rules_not_found_and_closed(bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    r = await bootstrapped_client.put(
        "/api/v2/theses/999999/invalidation-rules", json={"rules": [ALWAYS]}
    )
    assert r.status_code == 404 and r.json()["detail"]["code"] == "THESIS_NOT_FOUND"
    r = await bootstrapped_client.delete("/api/v2/theses/999999/invalidation-rules")
    assert r.status_code == 404

    tid = await _create(bootstrapped_client, "HPG")
    assert (await bootstrapped_client.post(f"/api/v1/thesis/{tid}/close")).status_code == 200
    r = await bootstrapped_client.put(
        f"/api/v2/theses/{tid}/invalidation-rules", json={"rules": [ALWAYS]}
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "THESIS_CLOSED"
    assert "mở lại" in r.json()["detail"]["message"]


async def test_rules_endpoints_require_credentials_when_exposed(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        url = "/api/v2/theses/1/invalidation-rules"
        assert (await remote.put(url, json={"rules": [ALWAYS]})).status_code == 401
        assert (await remote.delete(url)).status_code == 401
        assert (await remote.get("/api/v2/screens/plans")).status_code == 401
