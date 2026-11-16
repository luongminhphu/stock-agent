"""Cloudflare Access JWT sign-in (src/api/cf_access.py), no network: keys are generated here."""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from src.api import cf_access
from src.api.auth import HEADER_NAME
from src.platform.config import Settings, settings

TEAM = "iobox-test.cloudflareaccess.com"
AUD = "aud-tag-123"
OWNER = "owner@example.com"
KEY = "k-" + "x" * 30

_SIGNING = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _token(
    *,
    key=_SIGNING,
    aud=AUD,
    iss=f"https://{TEAM}",
    email=OWNER,
    exp_in: int = 600,
) -> str:
    now = int(time.time())
    claims = {"aud": [aud], "iss": iss, "iat": now, "nbf": now, "exp": now + exp_in}
    if email is not None:
        claims["email"] = email
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def access(monkeypatch):
    monkeypatch.setattr(settings, "cf_access_team_domain", TEAM)
    monkeypatch.setattr(settings, "cf_access_aud", AUD)
    monkeypatch.setattr(settings, "cf_access_allowed_emails_raw", OWNER)
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr(""))
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(cf_access, "_signing_key", lambda token, team: _SIGNING.public_key())


@pytest.fixture
async def loopback_client(app):
    # cloudflared connects from loopback: with Access configured that must not be trusted.
    transport = ASGITransport(app=app, client=("127.0.0.1", 5555))
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_valid_access_jwt_grants_api_and_app(access, loopback_client):
    h = {cf_access.HEADER_NAME: _token()}
    assert (await loopback_client.get("/api/v1/me", headers=h)).status_code == 200
    r = await loopback_client.get("/app", headers=h)
    assert r.status_code == 200 and "cache-control" in r.headers


async def test_access_cookie_is_accepted(access, loopback_client):
    loopback_client.cookies.set(cf_access.COOKIE_NAME, _token())
    assert (await loopback_client.get("/api/v1/me")).status_code == 200


async def test_login_page_skips_to_app_when_signed_in(access, loopback_client):
    r = await loopback_client.get("/app/login", headers={cf_access.HEADER_NAME: _token()})
    assert r.status_code == 303 and r.headers["location"] == "/app"


async def test_loopback_without_token_is_rejected(access, loopback_client):
    assert (await loopback_client.get("/api/v1/me")).status_code == 401
    r = await loopback_client.get("/app")
    assert r.status_code == 303 and r.headers["location"] == "/app/login"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: _token(key=_OTHER), id="forged-signature"),
        pytest.param(lambda: _token(aud="another-app"), id="wrong-aud"),
        pytest.param(lambda: _token(iss="https://evil.cloudflareaccess.com"), id="wrong-iss"),
        pytest.param(lambda: _token(exp_in=-3600), id="expired"),
        pytest.param(lambda: _token(email="stranger@example.com"), id="email-not-allowed"),
        pytest.param(lambda: _token(email=None), id="no-email-with-allowlist"),
        pytest.param(lambda: "not-a-jwt", id="garbage"),
    ],
)
async def test_invalid_access_jwt_is_rejected(access, loopback_client, token):
    r = await loopback_client.get("/api/v1/me", headers={cf_access.HEADER_NAME: token()})
    assert r.status_code == 401


async def test_hs256_token_signed_with_public_key_is_rejected(access, loopback_client):
    # Algorithm confusion: only RS256 is accepted.
    forged = jwt.encode(
        {"aud": AUD, "iss": f"https://{TEAM}", "iat": 0, "exp": int(time.time()) + 60},
        "s" * 32,
        algorithm="HS256",
    )
    r = await loopback_client.get("/api/v1/me", headers={cf_access.HEADER_NAME: forged})
    assert r.status_code == 401


async def test_email_allowlist_is_case_insensitive(access, loopback_client):
    h = {cf_access.HEADER_NAME: _token(email="Owner@Example.COM")}
    assert (await loopback_client.get("/api/v1/me", headers=h)).status_code == 200


async def test_empty_allowlist_trusts_the_access_policy(access, loopback_client, monkeypatch):
    monkeypatch.setattr(settings, "cf_access_allowed_emails_raw", "")
    h = {cf_access.HEADER_NAME: _token(email="anyone@example.com")}
    assert (await loopback_client.get("/api/v1/me", headers=h)).status_code == 200


async def test_api_key_still_works_alongside_access(access, loopback_client, monkeypatch):
    monkeypatch.setattr(settings, "dashboard_api_key", SecretStr(KEY))
    assert (await loopback_client.get("/api/v1/me", headers={HEADER_NAME: KEY})).status_code == 200
    assert (await loopback_client.get("/api/v1/me")).status_code == 401


async def test_unreachable_keys_fail_closed(access, loopback_client, monkeypatch):
    def boom(token, team):
        raise jwt.PyJWKClientError("certs endpoint down")

    monkeypatch.setattr(cf_access, "_signing_key", boom)
    r = await loopback_client.get("/api/v1/me", headers={cf_access.HEADER_NAME: _token()})
    assert r.status_code == 401


def test_team_domain_is_normalised_and_validated():
    s = Settings(cf_access_team_domain="https://IOBOX.cloudflareaccess.com/")
    assert s.cf_access_team_domain == "iobox.cloudflareaccess.com"
    with pytest.raises(ValueError):
        Settings(cf_access_team_domain="evil.example.com")
    assert not Settings(cf_access_team_domain="", cf_access_aud="x").cf_access_enabled
