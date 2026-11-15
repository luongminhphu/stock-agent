"""Error contract: 5xx never leaks exception text; trace ids; secrets redacted in logs."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.api.dto.v2 import CursorPage, Envelope, Meta, RequestModel
from src.api.errors import hide_exc, unhandled_exception_handler
from src.platform import logging as plog


async def test_unhandled_exception_is_generic_with_trace_id():
    app = FastAPI()
    app.add_exception_handler(Exception, unhandled_exception_handler)

    @app.get("/boom")
    async def boom():
        raise RuntimeError("password=hunter2 SELECT * FROM secrets")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        r = await c.get("/boom")
    body = r.json()
    assert r.status_code == 500
    assert "hunter2" not in r.text and "SELECT" not in r.text
    assert body["error"]["code"] == "INTERNAL" and len(body["error"]["trace_id"]) == 8


def test_hide_exc_message_has_no_exception_text():
    msg = hide_exc(ValueError("internal detail 42"), "Chưa lấy được giá FPT")
    assert msg.startswith("Chưa lấy được giá FPT (mã lỗi ") and "internal detail" not in msg


def test_redact_secrets(monkeypatch):
    monkeypatch.setattr(plog, "_secret_cache", ("sk-very-secret-value",))
    out = plog.redact_secrets(None, "info", {"event": "x", "url": "Bearer sk-very-secret-value"})
    assert out["url"] == "Bearer ***"


def test_v2_dto_conventions():
    env = Envelope[CursorPage[int]](
        data=CursorPage[int](items=[1, 2], next_cursor="abc"),
        meta=Meta(generated_at=datetime(2026, 11, 15, tzinfo=UTC), partial=["rrg"]),
    )
    assert env.model_dump()["meta"]["partial"] == ["rrg"]

    class Body(RequestModel):
        ticker: str

    with pytest.raises(ValueError):
        Body(ticker="FPT", user_id="other")  # extra fields rejected (mass assignment)
