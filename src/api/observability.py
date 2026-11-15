"""Per-request trace id + timing (observability-by-default).

Owner: api segment. Binds ``request_id`` into structlog contextvars so every log
line emitted while serving a request carries it, echoes it as ``X-Request-ID``
and logs one ``api.request`` line per /api call with status and duration.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from starlette.requests import Request
from starlette.responses import Response

from src.platform.logging import get_logger

logger = get_logger(__name__)
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


async def request_context_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex[:12]
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    started = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        if request.url.path.startswith("/api/"):
            logger.info(
                "api.request",
                method=request.method,
                path=request.url.path,
                status=status,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        structlog.contextvars.clear_contextvars()
