"""/api/v2 routes: envelope shape, partial on provider failure, search, board screen, auth."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.api.deps import get_quote_service
from src.platform.config import settings


@dataclass
class Q:
    ticker: str
    price: float
    change: float
    change_pct: float
    timestamp: datetime = datetime(2026, 11, 14, 7, 5, tzinfo=UTC)


class OkQuotes:
    async def get_bulk_quotes(self, tickers: list[str]) -> list[Q]:
        return [Q("VNINDEX", 1284.56, 6.1, 0.48), Q("VN30", 1352.1, -2.4, -0.18)]


class BrokenQuotes:
    async def get_bulk_quotes(self, tickers: list[str]) -> list[Q]:
        raise RuntimeError("provider said: secret-token-123")


async def test_market_strip_envelope(app, client) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_quote_service] = OkQuotes
    r = await client.get("/api/v2/shell/market-strip")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"data", "meta"}
    assert body["meta"]["partial"] == []
    items = body["data"]["items"]
    assert [i["symbol"] for i in items] == ["VNINDEX", "VN30"]
    assert abs(items[0]["change_ratio"] - 0.0048) < 1e-9
    assert body["data"]["as_of_time"].startswith("2026-11-14T07:05")


async def test_market_strip_provider_failure_is_partial_not_500(app, client) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_quote_service] = BrokenQuotes
    r = await client.get("/api/v2/shell/market-strip")
    assert r.status_code == 200
    body = r.json()
    assert body["meta"]["partial"] == ["quotes"]
    assert body["data"] == {"items": [], "as_of_time": None}
    assert "secret-token" not in r.text


async def test_symbol_search(bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    r = await bootstrapped_client.get("/api/v2/symbols", params={"q": "FPT", "limit": 3})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["query"] == "FPT"
    assert data["items"][0]["ticker"] == "FPT"
    assert len(data["items"]) <= 3


async def test_symbol_search_validates_input(client) -> None:  # type: ignore[no-untyped-def]
    assert (await client.get("/api/v2/symbols", params={"q": ""})).status_code == 422
    assert (await client.get("/api/v2/symbols", params={"q": "F", "limit": 500})).status_code == 422


async def test_v2_requires_credentials_when_exposed(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        for path in ("/api/v2/shell/market-strip", "/api/v2/symbols?q=FPT"):
            r = await remote.get(path)
            assert r.status_code == 401, path


async def test_board_screen_empty_user_envelope(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-board-v2"
    r = await bootstrapped_client.get("/api/v2/screens/board")
    assert r.status_code == 200
    body = r.json()
    assert body["data"]["rows"] == []
    s = body["data"]["summary"]
    assert s["holdings"] == 0 and s["holdings_wins"] is None
    assert s["plan_lights"] == {"xanh": 0, "vang": 0, "do": 0, "none": 0}
    assert body["meta"]["as_of"] and body["meta"]["partial"] == []


async def test_board_screen_requires_credentials_when_exposed(app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        assert (await remote.get("/api/v2/screens/board")).status_code == 401


async def test_ticker_screen_validation_and_unknown(app, client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_baserate_service, get_ohlcv_service, get_quote_service
    from src.market.registry import registry

    for dep in (get_quote_service, get_baserate_service, get_ohlcv_service):
        app.dependency_overrides[dep] = object

    assert (await client.get("/api/v2/screens/ticker/fpt")).status_code == 422  # lower-case
    monkeypatch.setattr(registry, "get", lambda t: None)
    r = await client.get("/api/v2/screens/ticker/ZZZ9")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "TICKER_NOT_FOUND"


async def test_ticker_screen_envelope_with_failing_panels(app, client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import (
        get_baserate_service,
        get_ohlcv_service,
        get_quote_service,
        get_session_factory,
    )

    class Broken:
        async def get_quote(self, t: str) -> None:
            raise RuntimeError("secret-token-123")

        async def analyze(self, t: str) -> None:
            raise RuntimeError("secret-token-123")

        async def get_latest_candles(self, t: str, n: int) -> list[object]:
            return []

    def no_db() -> None:
        raise RuntimeError("db down")

    for dep in (get_quote_service, get_baserate_service, get_ohlcv_service):
        app.dependency_overrides[dep] = Broken
    app.dependency_overrides[get_session_factory] = lambda: no_db
    r = await client.get("/api/v2/screens/ticker/FPT")
    assert r.status_code == 200
    body = r.json()
    assert body["data"]["ticker"] == "FPT" and body["data"]["name"]
    assert body["meta"]["partial"] == [
        "quote",
        "evidence",
        "plan",
        "position",
        "journal",
        "watched",
    ]
    assert "secret-token" not in r.text


async def test_today_screen_phase_validation_and_envelope(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-today-v2"
    bad = await bootstrapped_client.get("/api/v2/screens/today", params={"phase": "night"})
    assert bad.status_code == 422
    r = await bootstrapped_client.get("/api/v2/screens/today", params={"phase": "eod"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["phase"] == "eod" and data["brief"] is None
    assert data["plans"] == [] and data["decisions"] == []


async def test_market_screen_envelope(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id, get_quote_service

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-market-v2"
    app.dependency_overrides[get_quote_service] = OkQuotes
    r = await bootstrapped_client.get("/api/v2/screens/market")
    assert r.status_code == 200
    data = r.json()["data"]
    assert [i["symbol"] for i in data["indices"]] == ["VNINDEX", "VN30"]
    assert data["catalysts"] == [] and isinstance(data["heatmap"], list)


async def test_plans_screen_envelope(app, bootstrapped_client) -> None:  # type: ignore[no-untyped-def]
    from src.api.deps import get_current_user_id

    app.dependency_overrides[get_current_user_id] = lambda: "nobody-plans-v2"
    r = await bootstrapped_client.get("/api/v2/screens/plans")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["plans"] == [] and data["journal"] == []
    assert data["tally"] == {"evaluated": 0, "correct": 0, "incorrect": 0, "mixed": 0, "pending": 0}


def test_story_dtos_accept_story_dicts_and_default_empty() -> None:
    from src.api.dto.v2.screens import BoardRowOut, StoryOut, TickerScreenOut

    story = {
        "kind": "dip",
        "headline": "h",
        "evidence": {
            "n": 3,
            "wins": 2,
            "last_date": "2025-01-02",
            "worst_dip": -0.1,
            "small_sample": True,
        },
        "personal": False,
        "numbers": {"a": 1, "b": 0.5, "c": "x", "d": None},
    }
    assert StoryOut.model_validate(story).evidence.n == 3  # type: ignore[union-attr]
    assert (
        "stories" in BoardRowOut.model_fields
        and TickerScreenOut.model_fields["stories"].default == []
    )
    assert TickerScreenOut.model_fields["watched"].default is False
