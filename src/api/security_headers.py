"""Security headers for every response (SEC-17).

Owner: api segment. The Content-Security-Policy whitelists the inline theme
bootstrap script of index.html by hash (computed at startup, so editing the
script never silently breaks the page) and the CDN still used for Chart.js until
the in-house SVG chart core replaces it (Giai đoạn 3).
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from starlette.requests import Request
from starlette.responses import Response

_INLINE_SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.DOTALL)

# Temporary third-party origins (remove when Chart.js / Google Fonts are dropped).
_CDN_SCRIPTS = "https://cdn.jsdelivr.net"
_FONT_CSS = "https://fonts.googleapis.com"
_FONT_FILES = "https://fonts.gstatic.com"


def inline_script_hashes(*html_files: Path) -> list[str]:
    hashes: list[str] = []
    for f in html_files:
        if not f.exists():
            continue
        for body in _INLINE_SCRIPT_RE.findall(f.read_text(encoding="utf-8")):
            digest = hashlib.sha256(body.encode("utf-8")).digest()
            hashes.append(f"'sha256-{base64.b64encode(digest).decode()}'")
    return hashes


def build_csp(script_hashes: list[str]) -> str:
    return "; ".join(
        [
            "default-src 'self'",
            f"script-src 'self' {' '.join(script_hashes)} {_CDN_SCRIPTS}".replace("  ", " "),
            # Legacy dashboard still renders many style="" attributes.
            f"style-src 'self' 'unsafe-inline' {_FONT_CSS}",
            f"font-src 'self' {_FONT_FILES}",
            "img-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def make_security_headers_middleware(
    csp: str,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    async def _middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("Content-Security-Policy", csp)
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    return _middleware
