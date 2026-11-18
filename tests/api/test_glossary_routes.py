"""/api/v2/glossary and /api/v2/settings/level: envelope shape, errors, auth."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.glossary.service import GlossaryService, SuggestionInput
from src.platform.config import settings
from src.platform.db import AsyncSessionLocal

SUGGESTION = SuggestionInput(
    term="Free float",
    definition="Free float là số cổ phiếu được tự do mua bán trên sàn, không bị cổ đông lớn nắm giữ lâu dài.",
    example="Công ty có 100 triệu cổ, cổ đông lớn giữ 70 triệu thì Free float là 30 triệu cổ.",
    why="Free float nhỏ khiến giá dễ biến động mạnh vì ít cổ phiếu được giao dịch.",
)
TERM_FIELDS = {
    "key",
    "term",
    "aliases",
    "definition",
    "example",
    "why",
    "level",
    "source",
    "ai_explained",
    "label",
}


async def _pending_id() -> int:
    async with AsyncSessionLocal() as s:
        return (await GlossaryService(s).add_pending(SUGGESTION)).id


async def test_list_and_filter_by_level(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/glossary")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"data", "meta"}
    items = body["data"]["items"]
    assert body["data"]["count"] == len(items) > 80
    assert set(items[0]) == TERM_FIELDS
    basic = (await client.get("/api/v2/glossary", params={"level": "co_ban"})).json()["data"]
    assert 0 < basic["count"] < len(items)
    assert {i["level"] for i in basic["items"]} == {"co_ban"}
    assert (await client.get("/api/v2/glossary", params={"level": "x"})).status_code == 422
    hits = (await client.get("/api/v2/glossary", params={"q": "drawdown"})).json()["data"]
    assert hits["items"][0]["key"] == "drawdown"


async def test_get_by_alias_without_diacritics(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/glossary/cat lo")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["key"] == "stop_loss" and data["term"] == "Stop-loss"
    assert data["source"] == "seed" and data["ai_explained"] is False and data["label"] is None


async def test_get_unknown_is_404_vietnamese(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/glossary/khong-co")
    assert r.status_code == 404
    assert r.json()["detail"] == {
        "code": "TERM_NOT_FOUND",
        "message": "Không tìm thấy thuật ngữ này.",
    }


async def test_find(client) -> None:  # type: ignore[no-untyped-def]
    text = "Giá chạm Stop-loss, Base rate 7/11 (n = 11), mà MA50 vẫn cao"
    r = await client.post("/api/v2/glossary/find", json={"text": text})
    assert r.status_code == 200
    data = r.json()["data"]
    assert [(m["key"], m["text"]) for m in data["matches"]] == [
        ("stop_loss", "Stop-loss"),
        ("base_rate", "Base rate"),
        ("ma50", "MA50"),
    ]
    m = data["matches"][0]
    assert text[m["start"] : m["end"]] == "Stop-loss"
    assert [t["key"] for t in data["terms"]] == ["stop_loss", "base_rate", "ma50"]
    bad = await client.post("/api/v2/glossary/find", json={"text": "x", "extra": 1})
    assert bad.status_code == 422
    too_long = await client.post("/api/v2/glossary/find", json={"text": "x" * 20_001})
    assert too_long.status_code == 422


async def test_suggestion_review_flow(client) -> None:  # type: ignore[no-untyped-def]
    sid = await _pending_id()
    pending = (await client.get("/api/v2/glossary/suggestions")).json()["data"]["items"]
    assert [(s["id"], s["status"], s["label"]) for s in pending] == [
        (sid, "pending", "AI giải thích")
    ]
    assert (await client.get("/api/v2/glossary/free float")).status_code == 404

    r = await client.post(f"/api/v2/glossary/suggestions/{sid}/approve")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "approved" and r.json()["data"]["reviewed_at"]
    term = (await client.get("/api/v2/glossary/free_float")).json()["data"]
    assert term["ai_explained"] is True and term["label"] == "AI giải thích"
    assert term["source"] == "ai"

    again = await client.post(f"/api/v2/glossary/suggestions/{sid}/reject")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "SUGGESTION_NOT_PENDING"
    missing = await client.post("/api/v2/glossary/suggestions/9999/approve")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "SUGGESTION_NOT_FOUND"
    listed = await client.get("/api/v2/glossary/suggestions", params={"status": "all"})
    assert [s["status"] for s in listed.json()["data"]["items"]] == ["approved"]


async def test_reject(client) -> None:  # type: ignore[no-untyped-def]
    sid = await _pending_id()
    r = await client.post(f"/api/v2/glossary/suggestions/{sid}/reject")
    assert r.status_code == 200 and r.json()["data"]["status"] == "rejected"
    assert (await client.get("/api/v2/glossary/free float")).status_code == 404


async def test_level_setting(client) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/settings/level")
    assert r.status_code == 200 and r.json()["data"] == {"level": "co_ban"}
    r = await client.put("/api/v2/settings/level", json={"level": "chuyen_sau"})
    assert r.status_code == 200 and r.json()["data"] == {"level": "chuyen_sau"}
    assert (await client.get("/api/v2/settings/level")).json()["data"]["level"] == "chuyen_sau"
    bad = await client.put("/api/v2/settings/level", json={"level": "expert"})
    assert bad.status_code == 422


async def test_failure_is_hidden(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def boom(self, *a, **k):  # type: ignore[no-untyped-def]
        raise RuntimeError("db said: secret-token-123")

    monkeypatch.setattr(GlossaryService, "list_terms", boom)
    r = await client.get("/api/v2/glossary")
    assert r.status_code == 500
    assert "secret-token" not in r.text
    assert r.json()["detail"].startswith("Không tải được bảng thuật ngữ")


async def test_requires_credentials_when_exposed(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        for method, path in (
            ("GET", "/api/v2/glossary"),
            ("GET", "/api/v2/glossary/stop_loss"),
            ("POST", "/api/v2/glossary/find"),
            ("GET", "/api/v2/glossary/suggestions"),
            ("POST", "/api/v2/glossary/suggestions/1/approve"),
            ("POST", "/api/v2/glossary/suggestions/1/reject"),
            ("GET", "/api/v2/settings/level"),
            ("PUT", "/api/v2/settings/level"),
        ):
            r = await remote.request(method, path, json={"text": "x", "level": "co_ban"})
            assert r.status_code == 401, path
