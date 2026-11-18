"""POST /api/v1/pretrade/check: thin adapter returning the Base rate card (no verdict)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.platform.config import settings
from src.thesis.invalidation_rules import RuleCheck
from src.thesis.pretrade_card import BaseRateCard, Explanation, RiskCheck, StatSection

LEGACY_FIELDS = {
    "verdict",
    "confidence",
    "alignment",
    "proceed_recommendation",
    "resolution_steps",
    "blocking_issues",
    "confidence_explanation",
    "base_rate_card",
}


def make_card(
    action: str = "SELL", explanation: str = "Các con số là thống kê lịch sử."
) -> BaseRateCard:
    stats = {
        "baserate": StatSection(
            kind="baserate",
            available=True,
            summary="7/11 lần có lãi sau 20 phiên.",
            detail=["20 phiên: 7/11 lần có lãi (2015–2025)."],
            warnings=["Mẫu nhỏ (n=11)."],
            data={"condition": "x"},
        ),
        "drawdown": StatSection.unavailable("drawdown", "Chưa đủ lịch sử giá."),
        "liquidity": StatSection(kind="liquidity", available=True, summary="Thanh khoản ổn."),
        "vol_regime": StatSection(kind="vol_regime", available=True, summary="Biến động thấp."),
    }
    return BaseRateCard(
        ticker="HPG",
        intended_action=action,
        quantity=1000,
        price=25_000.0,
        summary="Base rate HPG: 7/11 lần có lãi sau 20 phiên.",
        stats=stats,
        risk_checks=[
            RiskCheck(code="no_position", level="block", message="Chưa có Position HPG để bán.")
        ],
        invalidation=[
            RuleCheck(
                label="Giá Close dưới MA50 và MA200",
                source="assumption",
                quantified=True,
                status="not_triggered",
                summary="Chưa xảy ra.",
                rule={"x": 1},
            )
        ],
        sizing_note="",
        explanation=Explanation(source="fallback", summary=explanation, points=["Biến động thấp."]),
    )


@pytest.mark.asyncio
async def test_pretrade_check_returns_card_shape(bootstrapped_client):
    seen: dict = {}

    async def _fake(self, **kwargs):  # noqa: ANN001, ANN003
        self.last_advice_id = 123
        seen.update(kwargs)
        return make_card()

    with patch("src.thesis.pretrade_service.PreTradeService.check_card", new=_fake):
        r = await bootstrapped_client.post(
            "/api/v1/pretrade/check",
            json={"ticker": "hpg", "intended_action": "SELL", "quantity": 1000},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {
        "ticker",
        "intended_action",
        "quantity",
        "summary",
        "stats",
        "risk_checks",
        "invalidation",
        "sizing_note",
        "explanation",
        "advice_id",
    }
    assert not LEGACY_FIELDS & set(body)
    assert body["advice_id"] == 123 and body["intended_action"] == "SELL"
    assert set(body["stats"]) == {"baserate", "drawdown", "liquidity", "vol_regime"}
    for s in body["stats"].values():
        assert set(s) == {"kind", "summary", "detail", "warnings", "available", "reason", "data"}
    assert body["stats"]["drawdown"] == {
        "kind": "drawdown",
        "data": {},
        "summary": "",
        "detail": [],
        "warnings": [],
        "available": False,
        "reason": "Chưa đủ lịch sử giá.",
    }
    assert body["risk_checks"] == [
        {"code": "no_position", "level": "block", "message": "Chưa có Position HPG để bán."}
    ]
    assert "rule" not in body["invalidation"][0]
    assert body["explanation"]["source"] == "fallback"
    assert seen["ticker"] == "HPG" and seen["intended_action"] == "SELL"
    assert seen["quantity"] == 1000


@pytest.mark.asyncio
async def test_pretrade_check_rejects_bad_action(bootstrapped_client):
    r = await bootstrapped_client.post(
        "/api/v1/pretrade/check", json={"ticker": "HPG", "intended_action": "SHORT"}
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_pretrade_check_service_error_is_hidden_503(bootstrapped_client):
    with patch(
        "src.thesis.pretrade_service.PreTradeService.check_card",
        new=AsyncMock(side_effect=RuntimeError("secret-internal-detail")),
    ):
        r = await bootstrapped_client.post("/api/v1/pretrade/check", json={"ticker": "HPG"})
    assert r.status_code == 503
    assert "HPG" in r.json()["detail"] and "secret-internal-detail" not in r.text


@pytest.mark.asyncio
async def test_pretrade_check_forbidden_wording_is_hidden_503(bootstrapped_client):
    card = make_card(explanation="HPG sẽ tăng, nên mua thêm.")
    with patch(
        "src.thesis.pretrade_service.PreTradeService.check_card",
        new=AsyncMock(return_value=card),
    ):
        r = await bootstrapped_client.post("/api/v1/pretrade/check", json={"ticker": "HPG"})
    assert r.status_code == 503
    assert "sẽ tăng" not in r.text and "forbidden" not in r.text


@pytest.mark.asyncio
async def test_pretrade_check_requires_auth(monkeypatch, app):
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    check = AsyncMock(return_value=make_card())
    with patch("src.thesis.pretrade_service.PreTradeService.check_card", new=check):
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            r = await ac.post("/api/v1/pretrade/check", json={"ticker": "HPG"})
    assert r.status_code == 401
    check.assert_not_awaited()
