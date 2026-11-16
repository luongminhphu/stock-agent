"""Cloudflare Access JWT verification (owner sign-in through Cloudflare, e.g. Google).

Owner: api segment.

When the app is published through a Cloudflare Tunnel behind an Access application,
Cloudflare adds a signed JWT to every request it forwards (header
``Cf-Access-Jwt-Assertion``, also the ``CF_Authorization`` cookie). Verifying it here
means the app trusts the Access sign-in without a second password, and a request
that reaches the origin any other way (a process on the host, a mis-edited tunnel
route, a deleted Access policy) still carries no valid token and is rejected.

Checks, all required:
* RS256 signature against the team's public keys
  (``https://<team>.cloudflareaccess.com/cdn-cgi/access/certs``, cached);
* ``aud`` contains the Access application's AUD tag (``CF_ACCESS_AUD``);
* ``iss`` is the team domain; ``exp`` / ``nbf`` / ``iat`` valid (60 s leeway);
* when ``CF_ACCESS_ALLOWED_EMAILS`` is set, the ``email`` claim is in it.

Key fetching uses the blocking ``PyJWKClient``, so verification runs in a worker
thread; keys are cached for an hour and re-fetched on an unknown ``kid``.
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Request

from src.platform.config import settings
from src.platform.logging import get_logger

logger = get_logger(__name__)

HEADER_NAME = "Cf-Access-Jwt-Assertion"
COOKIE_NAME = "CF_Authorization"
_ALGORITHMS = ["RS256"]
_LEEWAY_S = 60
_JWKS_TIMEOUT_S = 5
_JWKS_LIFESPAN_S = 3600


@lru_cache(maxsize=4)
def _jwks_client(team_domain: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(
        f"https://{team_domain}/cdn-cgi/access/certs",
        cache_keys=True,
        lifespan=_JWKS_LIFESPAN_S,
        timeout=_JWKS_TIMEOUT_S,
    )


def _signing_key(token: str, team_domain: str) -> Any:
    """Public key for ``token``'s ``kid`` (patched in tests)."""
    return _jwks_client(team_domain).get_signing_key_from_jwt(token).key


def verify_token(token: str) -> str | None:
    """Return the identity (email, or service-token common name) or None if invalid."""
    team = settings.cf_access_team_domain
    try:
        claims = jwt.decode(
            token,
            _signing_key(token, team),
            algorithms=_ALGORITHMS,
            audience=settings.cf_access_aud,
            issuer=f"https://{team}",
            leeway=_LEEWAY_S,
            options={"require": ["exp", "iat", "iss", "aud"]},
        )
    except jwt.PyJWKClientError as exc:
        # Keys unreachable or unknown kid: an infrastructure problem, not a bad user.
        logger.warning("api.cf_access.keys_unavailable", error=type(exc).__name__)
        return None
    except jwt.InvalidTokenError as exc:
        logger.info("api.cf_access.token_rejected", reason=type(exc).__name__)
        return None

    email = str(claims.get("email") or "").strip().lower()
    allowed = settings.cf_access_allowed_emails
    if allowed and email not in allowed:
        logger.warning("api.cf_access.email_not_allowed")
        return None
    return email or str(claims.get("common_name") or "service-token")


def _token_from(request: Request) -> str:
    return request.headers.get(HEADER_NAME, "") or request.cookies.get(COOKIE_NAME, "")


async def authenticated_identity(request: Request) -> str | None:
    """Verified Access identity for this request, or None (also when not configured)."""
    if not settings.cf_access_enabled:
        return None
    token = _token_from(request)
    if not token:
        return None
    return await asyncio.to_thread(verify_token, token)
