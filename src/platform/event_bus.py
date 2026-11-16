"""
In-Process Async Event Bus — Platform V2
Lightweight pub/sub using asyncio.Queue. No external broker required.

Design decisions:
- Single global bus instance (singleton via get_event_bus()).
- Handlers are async coroutines (sync handlers are rejected at subscribe time).
- Each handler runs under its own timeout and try/except: one slow or failing
  subscriber never affects the others, and the worker keeps running.
- Failures go to a **bounded** dead-letter list (oldest dropped first) and are
  logged with structlog (``event_bus.handler_failed`` / ``event_bus.handler_timeout``).
- Dedup per (event_type, dedup_key): a key is *recorded* only after every handler
  delivered the event successfully. While an event is queued its key is "in flight",
  so a burst of duplicates is still collapsed to one; if delivery fails the key is
  released and a later publish can retry.
- Delivery is at-most-once and in memory. External side effects that must survive a
  restart or cross the api/bot process boundary (Discord, paid AI calls) go through
  the ``outbox`` table instead (``src/platform/outbox.py``).
- asyncio-native; does not support threading.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from collections import defaultdict, deque
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from src.platform.events import DomainEvent
from src.platform.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=DomainEvent)
Handler = Callable[[Any], Coroutine[Any, Any, None]]
TypedHandler = Callable[[T], Coroutine[Any, Any, None]]

# Dedup window: same (event_type, dedup_key) won't re-trigger within this window.
DEFAULT_DEDUP_WINDOW = timedelta(minutes=60)
# Per-handler timeout. Generous on purpose: some handlers make an AI call (AIClient has
# its own 60 s timeout plus 429/5xx retries). Override per subscription with ``timeout=``.
DEFAULT_HANDLER_TIMEOUT_S = 180.0
# Dead letters kept in memory (oldest dropped first); the running total is in stats().
DEAD_LETTER_MAX = 200
# Delivered dedup keys older than this are pruned once the map grows past the limit.
_DEDUP_RETENTION = timedelta(hours=24)
_DEDUP_PRUNE_AT = 2048
_ERROR_MAX = 300


def _utcnow() -> datetime:
    # Naive UTC on purpose: DeadLetterEntry.failed_at has always been naive.
    return datetime.now(UTC).replace(tzinfo=None)


def _handler_name(handler: Any) -> str:
    name = getattr(handler, "__qualname__", None) or getattr(handler, "__name__", None)
    return str(name or handler)


class DeadLetterEntry:
    def __init__(self, event: DomainEvent, handler_name: str, error: Exception):
        self.event = event
        self.handler_name = handler_name
        self.error = error
        self.failed_at = _utcnow()

    def __repr__(self) -> str:
        return (
            f"DeadLetterEntry(event={type(self.event).__name__}, "
            f"handler={self.handler_name}, error={self.error!r})"
        )


class EventBus:
    """
    Async in-process event bus.

    Usage::

        bus = get_event_bus()

        @bus.subscribe(WatchlistScanCompletedEvent)
        async def handle(event: WatchlistScanCompletedEvent):
            ...

        await bus.publish(WatchlistScanCompletedEvent(user_id="u", ...))
    """

    def __init__(
        self,
        *,
        handler_timeout_s: float = DEFAULT_HANDLER_TIMEOUT_S,
        dead_letter_max: int = DEAD_LETTER_MAX,
    ) -> None:
        self._handlers: dict[type[DomainEvent], list[Handler]] = defaultdict(list)
        self._timeouts: dict[tuple[type[DomainEvent], Handler], float] = {}
        self._handler_timeout_s = handler_timeout_s
        # Queue items carry the full dedup key (or None) so the worker can record it
        # once delivery succeeded.
        self._queue: asyncio.Queue[tuple[DomainEvent, str | None]] = asyncio.Queue()
        self._dedup: dict[str, datetime] = {}  # full key → last successful delivery
        self._inflight: dict[str, int] = {}  # full key → queued, not yet delivered
        self._dead_letters: deque[DeadLetterEntry] = deque(maxlen=dead_letter_max)
        self._counters: dict[str, int] = {
            "published": 0,
            "delivered": 0,
            "handler_failures": 0,
            "handler_timeouts": 0,
            "dedup_suppressed": 0,
            "no_handler": 0,
            "dead_letter_total": 0,
        }
        self._running = False
        self._worker_task: asyncio.Task[None] | None = None

    # ── subscription ──────────────────────────────────────────────────────────

    def subscribe(
        self,
        event_type: type[T],
        dedup_window: timedelta | None = None,
        timeout: float | None = None,
    ) -> Callable[[TypedHandler[T]], TypedHandler[T]]:
        """
        Decorator to register an async handler for an event type.

            @bus.subscribe(WatchlistScanCompletedEvent)
            async def my_handler(event: WatchlistScanCompletedEvent): ...

        ``dedup_window`` is accepted for backward compatibility and ignored (dedup is a
        publish-side option). ``timeout`` overrides the bus default for this handler.
        """
        del dedup_window

        def decorator(fn: TypedHandler[T]) -> TypedHandler[T]:
            self.subscribe_handler(event_type, fn, timeout=timeout)
            return fn

        return decorator

    def subscribe_handler(
        self,
        event_type: type[T],
        handler: TypedHandler[T],
        timeout: float | None = None,
    ) -> None:
        """Programmatic subscription (no decorator syntax)."""
        if not inspect.iscoroutinefunction(handler):
            raise TypeError(
                f"Handler {_handler_name(handler)!r} must be an async function. "
                "Use `async def` or wrap a sync function with asyncio.to_thread."
            )
        self._handlers[event_type].append(handler)
        if timeout is not None:
            self._timeouts[(event_type, handler)] = timeout
        logger.debug(
            "event_bus.subscribed",
            event_type=event_type.__name__,
            handler=_handler_name(handler),
        )

    # ── publishing ────────────────────────────────────────────────────────────

    async def publish(
        self,
        event: DomainEvent,
        dedup_key: str | None = None,
        dedup_window: timedelta = DEFAULT_DEDUP_WINDOW,
    ) -> bool:
        """
        Enqueue an event for delivery.

        Args:
            event:        The domain event to publish.
            dedup_key:    Optional dedup key. The event is dropped when the same key is
                          already queued, or was delivered successfully within
                          ``dedup_window``. A failed delivery does not block a retry.
            dedup_window: How long to suppress re-delivery for the same dedup_key.

        Returns:
            True if the event was enqueued, False if deduplicated.
        """
        return self._enqueue_nowait(event, dedup_key, dedup_window)

    def _enqueue_nowait(
        self,
        event: DomainEvent,
        dedup_key: str | None,
        dedup_window: timedelta,
    ) -> bool:
        """Dedup check + non-blocking enqueue (the queue is unbounded)."""
        full_key: str | None = None
        if dedup_key:
            full_key = f"{type(event).__name__}:{dedup_key}"
            last_delivered = self._dedup.get(full_key)
            recently = last_delivered is not None and _utcnow() - last_delivered < dedup_window
            if recently or self._inflight.get(full_key):
                self._counters["dedup_suppressed"] += 1
                logger.debug(
                    "event_bus.dedup_suppressed",
                    event_type=type(event).__name__,
                    dedup_key=dedup_key,
                    in_flight=not recently,
                )
                return False
            self._inflight[full_key] = self._inflight.get(full_key, 0) + 1

        self._queue.put_nowait((event, full_key))
        self._counters["published"] += 1
        logger.debug(
            "event_bus.published",
            event_type=type(event).__name__,
            event_id=event.event_id,
        )
        return True

    def publish_sync(
        self,
        event: DomainEvent,
        dedup_key: str | None = None,
        dedup_window: timedelta = DEFAULT_DEDUP_WINDOW,
    ) -> None:
        """
        Thread-safe synchronous publish. Use only from non-async contexts.
        Requires the bus worker loop to be running.
        """
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(self.publish(event, dedup_key, dedup_window))
            )
        else:
            loop.run_until_complete(self.publish(event, dedup_key, dedup_window))

    # ── worker loop ───────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the background event worker. Call once at app startup."""
        if self._running:
            logger.warning("event_bus.already_running")
            return
        self._running = True
        self._worker_task = asyncio.create_task(self._worker(), name="event-bus-worker")
        logger.info("event_bus.started")

    async def stop(self) -> None:
        """Graceful shutdown: drain the queue then stop the worker."""
        self._running = False
        await self._queue.join()
        if self._worker_task:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
        logger.info(
            "event_bus.stopped",
            dead_letters=len(self._dead_letters),
            dead_letter_total=self._counters["dead_letter_total"],
        )

    async def _worker(self) -> None:
        while self._running or not self._queue.empty():
            try:
                event, full_key = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except TimeoutError:
                continue
            try:
                delivered = await self._dispatch(event)
                self._settle_dedup(full_key, delivered)
            finally:
                self._queue.task_done()

    def _settle_dedup(self, full_key: str | None, delivered: bool) -> None:
        """Release the in-flight key; record it only when delivery succeeded."""
        if not full_key:
            return
        left = self._inflight.get(full_key, 0) - 1
        if left > 0:
            self._inflight[full_key] = left
        else:
            self._inflight.pop(full_key, None)
        if not delivered:
            return
        now = _utcnow()
        self._dedup[full_key] = now
        if len(self._dedup) > _DEDUP_PRUNE_AT:
            cutoff = now - _DEDUP_RETENTION
            for key in [k for k, seen in self._dedup.items() if seen < cutoff]:
                del self._dedup[key]

    async def _dispatch(self, event: DomainEvent) -> bool:
        """Run every handler in isolation. True when all of them succeeded."""
        event_type = type(event)
        handlers = list(self._handlers.get(event_type, []))
        if not handlers:
            # WARNING (was DEBUG): a published event with zero subscribers is
            # almost always a wiring bug — e.g. ProactiveWatchRequestedEvent
            # fired 3x/day for months while ProactiveWatchListener was never
            # instantiated, and nobody noticed because this was a debug log.
            self._counters["no_handler"] += 1
            logger.warning(
                "event_bus.no_handlers",
                event_type=event_type.__name__,
                hint="event dropped — check bootstrap wiring",
            )
            return False

        all_ok = True
        for handler in handlers:
            timeout = self._timeouts.get((event_type, handler), self._handler_timeout_s)
            try:
                await asyncio.wait_for(handler(event), timeout=timeout)
            except TimeoutError as exc:
                all_ok = False
                self._counters["handler_timeouts"] += 1
                logger.error(
                    "event_bus.handler_timeout",
                    event_type=event_type.__name__,
                    event_id=event.event_id,
                    handler=_handler_name(handler),
                    timeout_s=timeout,
                )
                self._dead_letter(event, handler, exc)
            except Exception as exc:
                all_ok = False
                self._counters["handler_failures"] += 1
                logger.error(
                    "event_bus.handler_failed",
                    event_type=event_type.__name__,
                    event_id=event.event_id,
                    handler=_handler_name(handler),
                    error_type=type(exc).__name__,
                    error=str(exc)[:_ERROR_MAX],
                    exc_info=True,
                )
                self._dead_letter(event, handler, exc)
        if all_ok:
            self._counters["delivered"] += 1
        return all_ok

    def _dead_letter(self, event: DomainEvent, handler: Any, exc: Exception) -> None:
        self._dead_letters.append(DeadLetterEntry(event, _handler_name(handler), exc))
        self._counters["dead_letter_total"] += 1

    # ── observability ─────────────────────────────────────────────────────────

    @property
    def dead_letters(self) -> list[DeadLetterEntry]:
        return list(self._dead_letters)

    def clear_dead_letters(self) -> int:
        n = len(self._dead_letters)
        self._dead_letters.clear()
        return n

    def stats(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "queue_size": self._queue.qsize(),
            "registered_event_types": [t.__name__ for t in self._handlers],
            "total_handlers": sum(len(v) for v in self._handlers.values()),
            "dead_letter_count": len(self._dead_letters),
            "dead_letter_max": self._dead_letters.maxlen,
            "dedup_cache_size": len(self._dedup),
            "dedup_in_flight": len(self._inflight),
            "handler_timeout_s": self._handler_timeout_s,
            **self._counters,
        }


# ── singleton ──────────────────────────────────────────────────────────────────

_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Return the global EventBus singleton. Thread-safe initialization."""
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def reset_event_bus() -> None:
    """Reset the singleton — for use in tests only."""
    global _bus
    _bus = None


# ── transactional publishing ──────────────────────────────────────────────────

_PENDING_KEY = "_event_bus_pending"


def publish_after_commit(
    session: Any,
    event: DomainEvent,
    dedup_key: str | None = None,
    dedup_window: timedelta = DEFAULT_DEDUP_WINDOW,
    bus: EventBus | None = None,
) -> None:
    """Queue ``event`` for publication only when ``session``'s transaction commits.

    Use this instead of ``await bus.publish(...)`` whenever the event describes a
    state change written through ``session``: subscribers then never observe a
    change that was rolled back (dual-write). On rollback the pending events are
    discarded. Accepts an ``AsyncSession`` or a sync ``Session``.
    """
    from sqlalchemy import event as sa_event  # local: platform keeps import cost low

    sync_session = getattr(session, "sync_session", session)
    pending: list[tuple[DomainEvent, str | None, timedelta, EventBus | None]]
    pending = sync_session.info.setdefault(_PENDING_KEY, [])
    pending.append((event, dedup_key, dedup_window, bus))

    if sync_session.info.get(_PENDING_KEY + "_hooked"):
        return
    sync_session.info[_PENDING_KEY + "_hooked"] = True

    def _after_commit(sess: Any) -> None:
        items = sess.info.pop(_PENDING_KEY, [])
        for ev, key, window, target in items:
            try:
                (target or get_event_bus())._enqueue_nowait(ev, key, window)
            except Exception as exc:  # noqa: BLE001 — never break the caller's commit
                logger.error(
                    "event_bus.publish_after_commit_failed",
                    event_type=type(ev).__name__,
                    error=str(exc)[:_ERROR_MAX],
                    exc_info=True,
                )

    def _after_rollback(sess: Any) -> None:
        dropped = sess.info.pop(_PENDING_KEY, [])
        if dropped:
            logger.info("event_bus.dropped_after_rollback", count=len(dropped))

    sa_event.listen(sync_session, "after_commit", _after_commit)
    sa_event.listen(sync_session, "after_rollback", _after_rollback)


_SPAWN_KEY = "_event_bus_spawn_pending"
_SPAWNED: set[asyncio.Task[Any]] = set()  # strong refs: an unreferenced Task can be GC'd mid-run


def spawn_after_commit(session: Any, factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """Start ``factory()`` as a background task only after ``session`` commits.

    For follow-up work that needs the committed rows (e.g. an AI review of a trade). The
    coroutine must open its **own** session: the caller's session belongs to the request and
    may already be closed when the task runs. Dropped on rollback or when no loop is running.
    """
    from sqlalchemy import event as sa_event

    sync_session = getattr(session, "sync_session", session)
    sync_session.info.setdefault(_SPAWN_KEY, []).append(factory)
    if sync_session.info.get(_SPAWN_KEY + "_hooked"):
        return
    sync_session.info[_SPAWN_KEY + "_hooked"] = True

    def _after_commit(sess: Any) -> None:
        for fn in sess.info.pop(_SPAWN_KEY, []):
            try:
                task = asyncio.get_running_loop().create_task(fn())
            except RuntimeError:  # no running loop (sync tests, scripts)
                logger.debug("event_bus.spawn_after_commit_no_loop")
                continue
            _SPAWNED.add(task)
            task.add_done_callback(_SPAWNED.discard)

    def _after_rollback(sess: Any) -> None:
        sess.info.pop(_SPAWN_KEY, None)

    sa_event.listen(sync_session, "after_commit", _after_commit)
    sa_event.listen(sync_session, "after_rollback", _after_rollback)
