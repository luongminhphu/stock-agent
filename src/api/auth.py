"""Dashboard API access control (single-user mode).

Owner: api segment.

Authentication model (boring on purpose — one owner, one secret):

* ``DASHBOARD_API_KEY`` is the only credential.
* Scripts send it as the ``X-API-Key`` header.
* The browser posts it once to ``POST /api/auth/login`` and receives an HttpOnly,
  SameSite=Strict cookie holding ``HMAC-SHA256(key, purpose)``. JavaScript never
  sees the key, and SameSite=Strict blocks cross-site request forgery.
* Rotating the key invalidates every issued cookie.
* Cloudflare Access (optional, ``src/api/cf_access.py``): when CF_ACCESS_TEAM_DOMAIN and
  CF_ACCESS_AUD are set, a valid Access JWT (e.g. Google sign-in at Cloudflare) is
  enough, so DASHBOARD_API_KEY can be left empty when the app is only reached
  through the Access-protected tunnel. The key, if set, still works for scripts.
* When neither is configured, only loopback clients (and ENVIRONMENT=test) are
  allowed, so a fresh local checkout still works but an exposed port does not.
  With Access configured loopback is NOT trusted: cloudflared itself connects
  from loopback.

Authorization: there is exactly one principal, the owner (``OWNER_USER_ID``).
Routes that still carry ``{user_id}`` in the path must match it (see deps).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
from ipaddress import ip_address

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from src.api import cf_access
from src.platform.config import settings
from src.platform.logging import get_logger

logger = get_logger(__name__)

COOKIE_NAME = "sa_session"
HEADER_NAME = "X-API-Key"
_COOKIE_PURPOSE = b"stock-agent-dashboard-session-v1"
_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days
_FAILED_LOGIN_DELAY_S = 1.0


def _configured_key() -> str:
    return settings.dashboard_api_key.get_secret_value().strip()


def session_token(key: str) -> str:
    """Cookie value derived from the key; never reveals the key itself."""
    return hmac.new(key.encode(), _COOKIE_PURPOSE, hashlib.sha256).hexdigest()


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _has_valid_key(request: Request, key: str) -> bool:
    supplied = request.headers.get(HEADER_NAME, "")
    if supplied and hmac.compare_digest(supplied.encode(), key.encode()):
        return True
    cookie = request.cookies.get(COOKIE_NAME, "")
    return bool(cookie) and hmac.compare_digest(cookie, session_token(key))


async def is_authenticated(request: Request) -> bool:
    key = _configured_key()
    if key and _has_valid_key(request, key):
        return True
    if settings.cf_access_enabled:
        return await cf_access.authenticated_identity(request) is not None
    if not key:
        return settings.environment == "test" or _is_loopback(request)
    return False


async def require_api_access(request: Request) -> None:
    """Router-level dependency guarding every /api/* route."""
    if await is_authenticated(request):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "code": "AUTH_REQUIRED",
            "message": "Cần đăng nhập (Cloudflare Access hoặc DASHBOARD_API_KEY).",
        },
    )


# ── login / logout ──────────────────────────────────────────────────────────

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = {"extra": "forbid"}

    key: str = Field(..., min_length=1, max_length=512)


@router.post("/login", status_code=status.HTTP_204_NO_CONTENT)
async def login(body: LoginRequest, request: Request, response: Response) -> Response:
    key = _configured_key()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "AUTH_NOT_CONFIGURED",
                "message": "Máy chủ chưa đặt DASHBOARD_API_KEY.",
            },
        )
    if not hmac.compare_digest(body.key.strip().encode(), key.encode()):
        # Slow down guessing; never log the supplied value.
        await asyncio.sleep(_FAILED_LOGIN_DELAY_S)
        logger.warning(
            "api.auth.login_failed", client=request.client.host if request.client else ""
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_INVALID", "message": "Khoá truy cập không đúng."},
        )
    response.set_cookie(
        COOKIE_NAME,
        session_token(key),
        max_age=_COOKIE_MAX_AGE,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https" or settings.environment == "production",
        path="/",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> Response:
    response.delete_cookie(COOKIE_NAME, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
