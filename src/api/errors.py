"""API error contract (SEC-07, error-handling-as-design).

Owner: api segment.

* 4xx: domain errors map to a status + a user-facing message (Vietnamese where we
  own the copy). Raise ``api_error(...)`` or keep the existing domain message.
* 5xx / upstream failures: NEVER echo ``str(exc)`` — it can contain SQL, provider
  bodies or tokens. ``hide_exc`` logs the exception with a short trace id and
  returns a safe message that carries only that id, so the owner can grep logs.
* Unhandled exceptions: global handler returns the same shape.

Response shape stays backward compatible with the v1 frontend (``detail`` is a
string); v2 responses add ``error: {code, message, trace_id}``.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from src.platform.logging import get_logger

logger = get_logger(__name__)

GENERIC_MESSAGE = "Lỗi máy chủ, thử lại sau."


def new_trace_id() -> str:
    return uuid.uuid4().hex[:8]


def hide_exc(exc: BaseException, message: str, *, event: str = "api.error", **ctx: Any) -> str:
    """Log ``exc`` in full; return a client-safe message with a trace id."""
    trace_id = new_trace_id()
    logger.error(event, trace_id=trace_id, error_type=type(exc).__name__, exc_info=exc, **ctx)
    return f"{message} (mã lỗi {trace_id})"


def api_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    trace_id = new_trace_id()
    logger.error(
        "api.unhandled_exception",
        trace_id=trace_id,
        path=request.url.path,
        method=request.method,
        error_type=type(exc).__name__,
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"{GENERIC_MESSAGE} (mã lỗi {trace_id})",
            "error": {"code": "INTERNAL", "message": GENERIC_MESSAGE, "trace_id": trace_id},
        },
    )
