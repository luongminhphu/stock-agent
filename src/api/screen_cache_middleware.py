"""Evict the v2 screen cache after any successful write (owner decision 10/12/2026).

One rule for every write route, present and future, instead of a call in each handler.
Runs after the handler and its DB session have finished, so the write has committed.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from src.readmodel.screen_cache import evict_screens

_READS = {"GET", "HEAD", "OPTIONS"}


async def evict_screens_after_write(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    if (
        request.method not in _READS
        and request.url.path.startswith("/api/")
        and response.status_code < 400
    ):
        evict_screens()
    return response
