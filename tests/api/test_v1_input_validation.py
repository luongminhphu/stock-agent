"""Boundary validation for /api/v1 request DTOs and ticker params (SEC-08/09/10)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.api.dto.common import V1RequestModel
from src.api.routes.derivatives import OpenPositionRequest
from src.api.routes.portfolio import BuyRequest


@pytest.mark.asyncio
async def test_add_normalises_lowercase_ticker(auth_client):
    r = await auth_client.post("/api/v1/watchlist", json={"ticker": " fpt "})
    assert r.status_code == 201
    assert r.json()["ticker"] == "FPT"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"ticker": "<b>x</b>"},
        {"ticker": "AB"},
        {"ticker": "ABCDEFGHIJK"},
        {"ticker": "HPG", "note": "x" * 501},
        {"ticker": "HPG", "user_id": "someone-else"},
    ],
)
async def test_watchlist_add_rejects_bad_input(auth_client, body):
    r = await auth_client.post("/api/v1/watchlist", json=body)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_ticker_path_param_rejects_garbage(auth_client):
    r = await auth_client.delete("/api/v1/watchlist/%3Cb%3E")
    assert r.status_code == 422
    r = await auth_client.patch("/api/v1/watchlist/HPG/note", json={"note": "x" * 501})
    assert r.status_code == 422


def test_v1_request_dtos_forbid_extra_fields():
    for model in (BuyRequest, OpenPositionRequest):
        assert issubclass(model, V1RequestModel)
        assert model.model_config.get("extra") == "forbid"
    with pytest.raises(ValidationError):
        BuyRequest(ticker="HPG", qty=100, price=25_000, user_id="x")  # type: ignore[call-arg]


def test_trade_caps():
    with pytest.raises(ValidationError):
        BuyRequest(ticker="HPG", qty=2_000_000_000, price=25_000)
    with pytest.raises(ValidationError):
        BuyRequest(ticker="HPG", qty=100, price=50_000_000)


def test_derivative_code_pattern():
    ok = OpenPositionRequest(contract_code="vn30f2612", side="LONG", qty=1, entry_price=1300)
    assert ok.contract_code == "VN30F2612"
    for code in ("VN30F1M", "41I1GB000"):
        OpenPositionRequest(contract_code=code, side="SHORT", qty=1, entry_price=1300)
    with pytest.raises(ValidationError):
        OpenPositionRequest(contract_code="HPG", side="LONG", qty=1, entry_price=1300)
