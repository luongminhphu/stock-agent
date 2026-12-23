"""Short server cache for the /api/v2/screens/* reads (owner decision 10/12/2026).

Owner: readmodel. A full screen result is kept 30–60 s per user (+ ticker / phase / day) in
the shared ``DashboardTTLCache``; results with ``partial`` panels are never cached, so a
transient failure is retried on the next read. Writes evict these entries through
``invalidate_after_commit`` (``SCREEN_NAMESPACES`` is part of ``THESIS_VIEW_NAMESPACES``).

shortcut: the cache is per process (``uvicorn --workers 2``, bot writes do not evict it);
the short TTL bounds how long another process can show old numbers.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

SCREEN_TTL: dict[str, int] = {
    "screen_board": 60,
    "screen_ticker": 60,
    "screen_market": 60,
    "screen_today": 60,
    "screen_plans": 60,
    "screen_derivatives": 30,  # futures prices move fast within a session
}
SCREEN_NAMESPACES: tuple[str, ...] = tuple(SCREEN_TTL)

ScreenResult = tuple[dict[str, Any], list[str]]

# Bumped by every eviction: a screen computed across an eviction is not cached (it may hold
# rows from before the write).
_generation = 0


async def cached_screen(
    namespace: str,
    user_id: str,
    compute: Callable[[], Awaitable[ScreenResult]],
    *,
    extra: str = "",
) -> tuple[dict[str, Any], list[str], datetime]:
    """(data, partial, generated_at); data is a shallow copy the caller may extend."""
    from src.readmodel.cache_subscriber import get_cache  # noqa: PLC0415 — avoids an import cycle

    cache = get_cache()
    hit = cache.get(namespace, user_id, extra)
    if hit is not None:
        data, generated_at = hit
        return dict(data), [], generated_at
    started = _generation
    data, partial = await compute()
    generated_at = datetime.now(UTC)
    if not partial and started == _generation:
        cache.set(
            namespace, user_id, (dict(data), generated_at), ttl=SCREEN_TTL[namespace], extra=extra
        )
    return dict(data), partial, generated_at


def evict_screens() -> None:
    """Drop every cached screen (all users; the app has a single owner) after a write."""
    global _generation
    _generation += 1
    from src.readmodel.cache_subscriber import get_cache  # noqa: PLC0415 — avoids an import cycle

    for ns in SCREEN_NAMESPACES:
        get_cache().invalidate_namespace(ns)
