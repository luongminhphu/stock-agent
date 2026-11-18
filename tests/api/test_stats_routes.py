"""/api/v2/stats/*: auth, validation, two-layer DTO, Unavailable mapping, no exception leaks.

Happy paths run the real ``StatsService`` over fake sources (seeded synthetic candles, no
network); failure paths use a stub service. Both are injected with dependency overrides.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.api.deps import get_stats_service, get_symbol_registry
from src.api.routes.v2_stats import DEFAULT_CONDITION
from src.platform.config import settings
from src.stats.common import Unavailable
from src.stats.language import count_sentences, find_forbidden
from tests.market.test_stats_service import REGISTRY, _service

BODY_KEYS = {"summary", "detail", "data", "warnings", "unavailable"}


@pytest.fixture()
def stats(app):  # type: ignore[no-untyped-def]
    svc, _ = _service()
    app.dependency_overrides[get_stats_service] = lambda: svc
    app.dependency_overrides[get_symbol_registry] = lambda: REGISTRY
    return svc


def _plain(body: dict[str, Any]) -> None:
    assert set(body) == BODY_KEYS
    assert body["summary"].strip()
    assert find_forbidden(body["summary"]) == [], body["summary"]
    assert count_sentences(body["summary"]) <= 2, body["summary"]


async def _get_ok(client: AsyncClient, path: str, **params: Any) -> dict[str, Any]:
    r = await client.get(path, params=params)
    assert r.status_code == 200, r.text
    env = r.json()
    assert set(env) == {"data", "meta"}
    _plain(env["data"])
    return env["data"]


# ── happy paths ──────────────────────────────────────────────────────────────


async def test_baserate_default_condition_and_numbers(client, stats) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, "/api/v2/stats/aaa/baserate")
    data = body["data"]
    assert data["ticker"] == "AAA"  # upper-cased
    assert data["default_condition"] is True
    assert data["condition"] == DEFAULT_CONDITION
    assert [h["horizon"] for h in data["horizons"]] == [5, 20, 60, 250]
    h20 = data["horizons"][1]
    assert {"n_episodes", "p10", "p50", "p90", "baseline", "period_start", "period_end"} <= set(h20)
    assert h20["n_episodes"] > 0 and -1 < h20["p50"] < 1  # fractions, not percent
    assert body["detail"][0].startswith("Điều kiện mặc định")


async def test_baserate_custom_condition_and_horizons(client, stats) -> None:  # type: ignore[no-untyped-def]
    cond = {"type": "drawdown_from_high", "window": 250, "op": "lte", "threshold": -0.2}
    body = await _get_ok(
        client, "/api/v2/stats/AAA/baserate", condition=json.dumps(cond), horizons="60,20"
    )
    assert body["data"]["default_condition"] is False
    assert body["data"]["condition"]["type"] == "drawdown_from_high"
    assert [h["horizon"] for h in body["data"]["horizons"]] == [20, 60]


@pytest.mark.parametrize(
    "path,params",
    [
        ("/api/v2/stats/AAA/drawdown", {}),
        ("/api/v2/stats/AAA/volregime", {}),
        ("/api/v2/stats/AAA/seasonality", {}),
        ("/api/v2/stats/AAA/valuation", {}),
        ("/api/v2/stats/AAA/event", {"kind": "earnings"}),
        ("/api/v2/stats/AAA/liquidity", {"position_value": 2e9}),
        ("/api/v2/stats/breadth", {"tickers": "aaa,BBB,ccc"}),
        ("/api/v2/stats/extremes", {"tickers": "AAA"}),
    ],
)
async def test_get_endpoints_return_two_layers(client, stats, path, params) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, path, **params)
    assert body["data"] is not None
    assert all(isinstance(line, str) for line in body["detail"])


async def test_liquidity_maps_unavailable_parts(client, stats) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, "/api/v2/stats/AAA/liquidity")
    fields = {u["field"]: u["reason"] for u in body["unavailable"]}
    assert "foreign_room" in fields and "exit" in fields  # no source / no position value
    assert body["data"]["exit"] is None and body["data"]["foreign_room_remaining"] is None
    assert 0 < body["data"]["price_limit"] < 1


async def test_valuation_has_no_pb_source(client, stats) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, "/api/v2/stats/AAA/valuation")
    assert "pe" in body["data"]["fields"]
    assert any(u["field"].startswith("pb") for u in body["unavailable"])


async def test_breadth_defaults_and_uppercases(client, stats) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, "/api/v2/stats/breadth", tickers="aaa,bbb")
    assert body["data"]["tickers"] == ["AAA", "BBB"]
    assert body["data"]["survivorship_bias"] is True


async def test_portfolio_post(client, stats) -> None:  # type: ignore[no-untyped-def]
    r = await client.post("/api/v2/stats/portfolio", json={"holdings": {"aaa": 3e8, "BBB": 1e8}})
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    _plain(body)
    assert body["data"]["weights"] == pytest.approx({"AAA": 0.75, "BBB": 0.25})
    assert body["data"]["concentration"]["top_share"] == pytest.approx(0.75)


async def test_decisions_post(client, stats) -> None:  # type: ignore[no-untyped-def]
    trades = [
        {
            "ticker": "AAA",
            "entry_date": f"2024-0{m}-03",
            "exit_date": f"2024-0{m}-20",
            "entry_price": 20000,
            "exit_price": 20000 + (500 if m % 2 else -300),
            "qty": 1000,
        }
        for m in range(1, 7)
    ]
    r = await client.post("/api/v2/stats/decisions", json={"trades": trades})
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    _plain(body)
    assert body["data"]["n_trades"] == 6 and body["data"]["wins"] == 3
    assert [b["benchmark"] for b in body["data"]["benchmarks"]] == ["VN-Index", "E1VFVN30"]


# ── auth ─────────────────────────────────────────────────────────────────────


async def test_stats_require_credentials(app, stats, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr("k-" + "x" * 30))
    monkeypatch.setattr(settings, "environment", "production")
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as remote:
        for path in (
            "/api/v2/stats/AAA/baserate",
            "/api/v2/stats/AAA/drawdown",
            "/api/v2/stats/breadth",
            "/api/v2/stats/extremes",
        ):
            assert (await remote.get(path)).status_code == 401, path
        r = await remote.post("/api/v2/stats/portfolio", json={"holdings": {"AAA": 1e8}})
        assert r.status_code == 401
        ok = await remote.get("/api/v2/stats/AAA/drawdown", headers={"X-API-Key": "k-" + "x" * 30})
        assert ok.status_code == 200


# ── validation ───────────────────────────────────────────────────────────────


async def test_invalid_condition_is_422_in_vietnamese(client, stats) -> None:  # type: ignore[no-untyped-def]
    for raw in ("{not json", json.dumps({"type": "price_vs_ma", "window": 1, "side": "above"})):
        r = await client.get("/api/v2/stats/AAA/baserate", params={"condition": raw})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert detail["code"] == "INVALID_CONDITION"
        assert detail["message"].startswith("Điều kiện không hợp lệ")
    r = await client.get(
        "/api/v2/stats/AAA/baserate",
        params={"condition": json.dumps({"type": "price_vs_ma", "window": 1, "side": "above"})},
    )
    assert "window" in r.json()["detail"]["message"]


@pytest.mark.parametrize("horizons", ["0", "abc", "5,20,60,120,250,30,10", "999"])
async def test_invalid_horizons_is_422(client, stats, horizons) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/stats/AAA/baserate", params={"horizons": horizons})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "INVALID_HORIZONS"


async def test_unknown_ticker_is_404(client, stats) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/v2/stats/ZZZ/drawdown")
    assert r.status_code == 404
    assert r.json()["detail"] == {
        "code": "TICKER_NOT_FOUND",
        "message": "Không tìm thấy Ticker ZZZ.",
    }
    r = await client.get("/api/v2/stats/breadth", params={"tickers": "AAA,ZZZ"})
    assert r.status_code == 404
    r = await client.post("/api/v2/stats/portfolio", json={"holdings": {"ZZZ": 1e8}})
    assert r.status_code == 404


async def test_market_index_is_accepted(client, stats) -> None:  # type: ignore[no-untyped-def]
    body = await _get_ok(client, "/api/v2/stats/VNINDEX/drawdown")
    assert body["data"]["ticker"] == "VNINDEX"


async def test_input_validation(client, stats) -> None:  # type: ignore[no-untyped-def]
    assert (await client.get("/api/v2/stats/A-B/drawdown")).status_code == 422
    assert (await client.get("/api/v2/stats/AAA/event")).status_code == 422  # kind required
    r = await client.get("/api/v2/stats/AAA/event", params={"kind": "split"})
    assert r.status_code == 422
    r = await client.get("/api/v2/stats/AAA/liquidity", params={"position_value": -5})
    assert r.status_code == 422
    many = ",".join(f"T{i:02d}" for i in range(51))
    r = await client.get("/api/v2/stats/breadth", params={"tickers": many})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "TOO_MANY_TICKERS"
    r = await client.get("/api/v2/stats/extremes", params={"tickers": "AAA,b;c"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "INVALID_TICKERS"
    big = {f"T{i:02d}": 1.0 for i in range(51)}
    assert (await client.post("/api/v2/stats/portfolio", json={"holdings": big})).status_code == 422
    assert (
        await client.post("/api/v2/stats/portfolio", json={"holdings": {"AAA": 0}})
    ).status_code == 422
    assert (
        await client.post("/api/v2/stats/portfolio", json={"holdings": {"AAA": 1}, "x": 1})
    ).status_code == 422  # extra fields forbidden
    trade = {
        "ticker": "AAA",
        "entry_date": "2024-02-01",
        "exit_date": "2024-01-01",
        "entry_price": 1,
        "exit_price": 1,
        "qty": 1,
    }
    assert (
        await client.post("/api/v2/stats/decisions", json={"trades": [trade]})
    ).status_code == 422
    ok = {**trade, "exit_date": "2024-03-01"}
    assert (
        await client.post("/api/v2/stats/decisions", json={"trades": [ok] * 201})
    ).status_code == 422
    assert (await client.post("/api/v2/stats/decisions", json={"trades": []})).status_code == 422


# ── Unavailable and failures (stub service) ──────────────────────────────────


class StubStats:
    """Every method returns ``result`` (or raises it when it is an exception)."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Any:
        async def method(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, args))
            if isinstance(self.result, BaseException):
                raise self.result
            return self.result

        return method


ALL_CALLS = [
    ("get", "/api/v2/stats/AAA/baserate", {}),
    ("get", "/api/v2/stats/AAA/drawdown", {}),
    ("get", "/api/v2/stats/AAA/valuation", {}),
    ("get", "/api/v2/stats/AAA/volregime", {}),
    ("get", "/api/v2/stats/AAA/liquidity", {}),
    ("get", "/api/v2/stats/AAA/event", {"kind": "ex_date"}),
    ("get", "/api/v2/stats/AAA/seasonality", {}),
    ("get", "/api/v2/stats/breadth", {}),
    ("get", "/api/v2/stats/extremes", {}),
    ("post", "/api/v2/stats/portfolio", {"holdings": {"AAA": 1e8}}),
    (
        "post",
        "/api/v2/stats/decisions",
        {
            "trades": [
                {
                    "ticker": "AAA",
                    "entry_date": "2024-01-02",
                    "exit_date": "2024-02-01",
                    "entry_price": 10,
                    "exit_price": 11,
                    "qty": 100,
                }
            ]
        },
    ),
]


async def _call(client: AsyncClient, method: str, path: str, payload: dict[str, Any]) -> Any:
    if method == "get":
        return await client.get(path, params=payload)
    return await client.post(path, json=payload)


@pytest.mark.parametrize("method,path,payload", ALL_CALLS)
async def test_whole_analysis_unavailable_is_200_with_reason(  # type: ignore[no-untyped-def]
    app, client, method, path, payload
) -> None:
    reason = "Chưa có dữ liệu giá của AAA."
    app.dependency_overrides[get_stats_service] = lambda: StubStats(Unavailable(reason=reason))
    app.dependency_overrides[get_symbol_registry] = lambda: REGISTRY
    r = await _call(client, method, path, payload)
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    _plain(body)
    assert body["data"] is None
    assert body["summary"] == reason
    assert len(body["unavailable"]) == 1 and body["unavailable"][0]["reason"] == reason


@pytest.mark.parametrize("method,path,payload", ALL_CALLS)
async def test_service_failure_is_500_without_exception_text(  # type: ignore[no-untyped-def]
    app, raw_client, method, path, payload
) -> None:
    secret = "postgres://user:secret-token-123@db"
    app.dependency_overrides[get_stats_service] = lambda: StubStats(RuntimeError(secret))
    app.dependency_overrides[get_symbol_registry] = lambda: REGISTRY
    r = await _call(raw_client, method, path, payload)
    assert r.status_code == 500
    assert "secret-token" not in r.text and "RuntimeError" not in r.text
    detail = r.json()["detail"]
    assert detail["code"] == "STATS_FAILED"
    assert detail["message"].startswith("Không tính được thống kê")
    assert "mã lỗi" in detail["message"]


async def test_forecast_wording_never_reaches_the_client(app, raw_client) -> None:  # type: ignore[no-untyped-def]
    """A report whose summary forecasts is rejected by the DTO validator (500, hidden)."""

    class Forecasting:
        def plain_summary(self) -> str:
            return "Giá sẽ tăng mạnh."

        def detail_lines(self) -> list[str]:
            return []

        def warnings(self) -> list[str]:
            return []

    from src.api.dto.v2 import stats as dto

    with pytest.raises(ValueError):
        dto._body(Forecasting(), None)

    class Svc:
        async def drawdown(self, ticker: str) -> Any:
            from src.stats.drawdown import analyze_drawdown
            from tests.stats.factories import random_frame

            report = analyze_drawdown(
                random_frame(400, seed=3, ticker="AAA"), as_of=date(2019, 6, 3)
            )
            return report.model_copy(update={"ticker": "sẽ tăng"})  # leaks into the summary

    app.dependency_overrides[get_stats_service] = Svc
    app.dependency_overrides[get_symbol_registry] = lambda: REGISTRY
    r = await raw_client.get("/api/v2/stats/AAA/drawdown")
    assert r.status_code == 500
    assert "sẽ tăng" not in r.text


async def test_baserate_passes_parsed_condition_and_horizons(app, client) -> None:  # type: ignore[no-untyped-def]
    stub = StubStats(Unavailable(reason="Chưa có dữ liệu."))
    app.dependency_overrides[get_stats_service] = lambda: stub
    app.dependency_overrides[get_symbol_registry] = lambda: REGISTRY
    cond = {"type": "rsi_band", "window": 14, "low": 0, "high": 30}
    r = await client.get(
        "/api/v2/stats/aaa/baserate",
        params={"condition": json.dumps(cond), "horizons": "20, 5,20"},
    )
    assert r.status_code == 200, r.text
    name, args = stub.calls[0]
    assert name == "baserate" and args[0] == "AAA" and args[2] == (5, 20)
    assert args[1].type == "rsi_band"
