"""Dashboard access control: API key header, session cookie, owner-only user_id."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.api.auth import COOKIE_NAME, HEADER_NAME, session_token
from src.platform.config import settings

KEY = "k-" + "x" * 30


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "environment", "production")


@pytest.fixture
async def remote_client(app):
    # A non-loopback client: what an exposed port or reverse proxy looks like.
    transport = ASGITransport(app=app, client=("203.0.113.7", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_api_rejects_without_credentials(with_key, remote_client):
    r = await remote_client.get("/api/v1/plans")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "AUTH_REQUIRED"


async def test_api_accepts_header_key(with_key, remote_client):
    r = await remote_client.get("/api/v1/me", headers={HEADER_NAME: KEY})
    assert r.status_code == 200


async def test_api_rejects_wrong_key(with_key, remote_client):
    r = await remote_client.get("/api/v1/me", headers={HEADER_NAME: KEY + "nope"})
    assert r.status_code == 401


async def test_login_sets_httponly_cookie_that_grants_access(with_key, remote_client):
    r = await remote_client.post("/api/auth/login", json={"key": KEY})
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie
    assert KEY not in r.headers["set-cookie"]  # the key itself never goes to the browser
    remote_client.cookies.set(COOKIE_NAME, session_token(KEY))
    assert (await remote_client.get("/api/v1/me")).status_code == 200


async def test_login_wrong_key(with_key, remote_client, monkeypatch):
    monkeypatch.setattr("src.api.auth._FAILED_LOGIN_DELAY_S", 0)
    r = await remote_client.post("/api/auth/login", json={"key": "wrong"})
    assert r.status_code == 401


async def test_legacy_dashboard_urls_redirect_to_app(with_key, remote_client):
    r = await remote_client.get("/dashboard")
    assert r.status_code == 308 and r.headers["location"] == "/app"
    r = await remote_client.get("/dashboard/login")
    assert r.status_code == 308 and r.headers["location"] == "/app/login"
    login = await remote_client.get("/app/login")
    assert login.status_code == 200 and 'id="login"' in login.text
    assert (await remote_client.get("/app/js/login.js")).status_code == 200


async def test_health_stays_public(with_key, remote_client):
    assert (await remote_client.get("/health")).status_code == 200


async def test_no_key_allows_only_loopback(monkeypatch, app, remote_client):
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr(""))
    monkeypatch.setattr(settings, "environment", "development")
    assert (await remote_client.get("/api/v1/me")).status_code == 401
    local = AsyncClient(
        transport=ASGITransport(app=app, client=("127.0.0.1", 1)), base_url="http://test"
    )
    async with local:
        assert (await local.get("/api/v1/me")).status_code == 200


async def test_path_user_id_must_be_owner(client):
    other = await client.get("/api/v1/readmodel/dashboard/someone-else/alerts/triggered")
    assert other.status_code == 403
    mine = await client.get(
        f"/api/v1/readmodel/dashboard/{settings.owner_user_id}/alerts/triggered"
    )
    assert mine.status_code == 200
    assert (await client.get("/api/v1/today-loop/someone-else")).status_code == 403


async def test_security_headers_present(client):
    r = await client.get("/health")
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "'sha256-" in csp  # inline theme bootstrap whitelisted by hash
    # legacy dashboard is gone: no CDN scripts, no Google Fonts
    assert "jsdelivr" not in csp and "googleapis" not in csp and "gstatic" not in csp
    assert r.headers["x-content-type-options"] == "nosniff"


async def test_new_app_requires_login(with_key, remote_client):
    r = await remote_client.get("/app")
    assert r.status_code == 303 and r.headers["location"] == "/app/login"
    ok = await remote_client.get("/app", headers={HEADER_NAME: KEY})
    assert ok.status_code == 200 and "stock-agent" in ok.text
    assert (await remote_client.get("/app/js/core/escape.js")).status_code == 200
