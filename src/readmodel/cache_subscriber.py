"""CacheSubscriber — readmodel cache invalidation via event bus.

Owner: readmodel segment.

Responsibility:
    Listen to domain events emitted by other segments and invalidate the
    module-level DashboardTTLCache in dashboard_service.py so that the next
    API poll picks up fresh data instead of a stale snapshot.

Wired events:
    WatchlistScanCompletedEvent
        → invalidate "scan_latest" for the event's user_id.
          Falls back to invalidate_all("scan_latest") if user_id is empty
          (legacy emitters that haven't been updated to Wave 3 yet).

    BriefingReadyEvent
        → invalidate "brief_latest" for the event's user_id.
          Same fallback behaviour as above.

Usage (app startup, e.g. src/platform/startup.py or lifespan hook)::

    from src.readmodel import CacheSubscriber
    CacheSubscriber.register()          # idempotent — safe to call multiple times

Direct cache busting (from a write path without going through the bus)::

    from src.readmodel import get_readmodel_cache
    get_readmodel_cache().invalidate("scan_latest", user_id)

Design notes:
- Handlers are thin: log + call cache primitive. No business logic.
- import from dashboard_service._cache is intentional — single source of truth
  for the shared cache instance.
- register() is idempotent via a module-level guard flag so double-calling
  at startup (e.g. during test setup) doesn't register duplicate handlers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from src.platform.event_bus import get_event_bus
from src.platform.events import (
    BriefFeedbackRecordedEvent,
    BriefingReadyEvent,
    ThesisClosedEvent,
    UserActionEvent,
    WatchlistScanCompletedEvent,
)
from src.platform.logging import get_logger
from src.readmodel import dashboard_service as _ds
from src.readmodel.cache import DashboardTTLCache
from src.readmodel.screen_cache import SCREEN_NAMESPACES

logger = get_logger(__name__)

_registered = False


def get_cache() -> DashboardTTLCache:
    """Return the shared DashboardTTLCache instance used by DashboardService.

    External callers (write paths in watchlist, briefing, thesis segments) can
    use this to bust specific cache entries immediately after a write without
    going through the event bus.

    Example::

        from src.readmodel.cache_subscriber import get_cache
        get_cache().invalidate("scan_latest", user_id)
    """
    return _ds._cache


# Views that read theses, positions or decisions (D-28).
THESIS_VIEW_NAMESPACES: tuple[str, ...] = (
    "thesis_detail",
    "stats",
    "attention",
    "recent_signals",
    *SCREEN_NAMESPACES,
)

_PENDING_KEY = "_readmodel_cache_invalidate_pending"


def _attention_cache() -> DashboardTTLCache:
    # AttentionService keeps its own TTL cache instance.
    from src.readmodel import attention_service  # noqa: PLC0415

    return attention_service._cache


def invalidate_user_views(
    user_id: str,
    namespaces: Iterable[str] | None = THESIS_VIEW_NAMESPACES,
    *,
    thesis_id: int | None = None,
) -> None:
    """Evict cached screens of ``user_id`` now.

    ``namespaces=None`` evicts every entry of the user. ``thesis_detail`` is narrowed to
    ``thesis_id`` when given, else every thesis of the user is evicted.
    """
    cache = get_cache()
    if namespaces is None:
        cache.invalidate_user(user_id)
        _attention_cache().invalidate_user(user_id)
        return
    for ns in namespaces:
        if ns == "attention":
            _attention_cache().invalidate_all_extras(ns, user_id)
        elif ns == "thesis_detail" and thesis_id is not None:
            cache.invalidate(ns, user_id, extra=str(thesis_id))
        else:
            cache.invalidate_all_extras(ns, user_id)


def invalidate_after_commit(
    session: Any,
    user_id: str,
    namespaces: Iterable[str] | None = THESIS_VIEW_NAMESPACES,
    *,
    thesis_id: int | None = None,
) -> None:
    """Evict cached screens of ``user_id`` only once ``session`` commits (D-28).

    Invalidating before commit let a concurrent read re-cache pre-commit rows for the TTL.
    On rollback nothing is evicted (nothing changed). A session without SQLAlchemy
    ``info`` (test doubles) is invalidated immediately. The cache is per process: this
    assumes a single API worker (see readmodel/README.md).
    """
    target = (user_id, None if namespaces is None else tuple(namespaces), thesis_id)
    sync_session = getattr(session, "sync_session", session)
    info = getattr(sync_session, "info", None)
    if not isinstance(info, dict):
        invalidate_user_views(target[0], target[1], thesis_id=target[2])
        return
    info.setdefault(_PENDING_KEY, []).append(target)
    if info.get(_PENDING_KEY + "_hooked"):
        return
    info[_PENDING_KEY + "_hooked"] = True

    from sqlalchemy import event as sa_event  # noqa: PLC0415

    def _after_commit(sess: Any) -> None:
        for uid, nss, tid in sess.info.pop(_PENDING_KEY, []):
            try:
                invalidate_user_views(uid, nss, thesis_id=tid)
            except Exception:  # noqa: BLE001 — never break the caller's commit
                logger.exception("cache.invalidate_after_commit_failed", user_id=uid)

    def _after_rollback(sess: Any) -> None:
        sess.info.pop(_PENDING_KEY, None)

    sa_event.listen(sync_session, "after_commit", _after_commit)
    sa_event.listen(sync_session, "after_rollback", _after_rollback)


class CacheSubscriber:
    """Registers event handlers on the global EventBus to invalidate readmodel cache."""

    @staticmethod
    def register() -> None:
        """Wire cache-invalidation handlers onto the global EventBus.

        Idempotent — safe to call multiple times (e.g. in tests).
        Only the first call registers; subsequent calls are no-ops.
        """
        global _registered
        if _registered:
            logger.debug("CacheSubscriber.register() skipped — already registered")
            return

        bus = get_event_bus()

        @bus.subscribe(WatchlistScanCompletedEvent)
        async def _on_scan_completed(event: WatchlistScanCompletedEvent) -> None:
            cache = get_cache()
            if event.user_id:
                cache.invalidate("scan_latest", event.user_id)
                logger.debug(
                    "cache.invalidated",
                    namespace="scan_latest",
                    user_id=event.user_id,
                    trigger="WatchlistScanCompletedEvent",
                )
            else:
                count = cache.invalidate_namespace("scan_latest")
                logger.debug(
                    "cache.invalidated_all",
                    namespace="scan_latest",
                    count=count,
                    trigger="WatchlistScanCompletedEvent",
                    reason="no user_id in event",
                )

        @bus.subscribe(BriefingReadyEvent)
        async def _on_briefing_ready(event: BriefingReadyEvent) -> None:
            cache = get_cache()
            if event.user_id:
                # D-27: entries are keyed by phase ("morning"/"eod"); invalidating extra=""
                # removed nothing, so a new brief stayed hidden for the TTL.
                cache.invalidate_all_extras("brief_latest", event.user_id)
                logger.debug(
                    "cache.invalidated",
                    namespace="brief_latest",
                    user_id=event.user_id,
                    trigger="BriefingReadyEvent",
                )
            else:
                count = cache.invalidate_namespace("brief_latest")
                logger.debug(
                    "cache.invalidated_all",
                    namespace="brief_latest",
                    count=count,
                    trigger="BriefingReadyEvent",
                    reason="no user_id in event",
                )

        @bus.subscribe(BriefFeedbackRecordedEvent)
        async def _on_brief_feedback(event: BriefFeedbackRecordedEvent) -> None:
            # D-27: brief_latest carries feedback_outcome; refresh it after feedback.
            get_cache().invalidate_all_extras("brief_latest", event.user_id)

        @bus.subscribe(UserActionEvent)
        async def _on_user_action(event: UserActionEvent) -> None:
            # D-28: trades (TradeUseCase, published after commit) and other user actions
            # change positions / theses behind these screens.
            if event.user_id:
                invalidate_user_views(event.user_id, thesis_id=event.thesis_id)

        @bus.subscribe(ThesisClosedEvent)
        async def _on_thesis_closed(event: ThesisClosedEvent) -> None:
            if event.user_id:
                invalidate_user_views(event.user_id, thesis_id=event.thesis_id or None)

        _registered = True
        logger.info(
            "CacheSubscriber.registered",
            events=[
                "WatchlistScanCompletedEvent",
                "BriefingReadyEvent",
                "BriefFeedbackRecordedEvent",
                "UserActionEvent",
                "ThesisClosedEvent",
            ],
        )
