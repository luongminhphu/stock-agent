"""
In-Process Async Event Bus — Platform V2
Lightweight pub/sub using asyncio.Queue. No external broker required.

Design decisions:
- Single global bus instance (singleton via get_event_bus()).
- Handlers are async coroutines; sync handlers are wrapped automatically.
- Dead-letter queue for failed handlers — never silently swallow errors.
- Dedup window per (event_type, dedup_key) to prevent signal spam.
- asyncio-native; does not support threading (use thread-safe queue wrapper if needed).
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from collections import defaultdict
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta
from typing import Any, TypeVar

from src.platform.events import DomainEvent

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=DomainEvent)
Handler = Callable[[Any], Coroutine[Any, Any, None]]
TypedHandler = Callable[[T], Coroutine[Any, Any, None]]

# Dedup window: same (event_type, dedup_key) won't re-trigger within this window.
DEFAULT_DEDUP_WINDOW = timedelta(minutes=60)


class DeadLetterEntry:
    def __init__(self, event: DomainEvent, handler_name: str, error: Exception):
        self.event = event
        self.handler_name = handler_name
        self.error = error
        self.failed_at = datetime.utcnow()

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

        @bus.subscribe(SignalDetectedEvent)
        async def handle_signal(event: SignalDetectedEvent):
            ...

        await bus.publish(SignalDetectedEvent(symbol="VCB", ...))
    """

    def __init__(self) -> None:
        self._handlers: dict[type[DomainEvent], list[Handler]] = defaultdict(list)
        self._queue: asyncio.Queue[DomainEvent] = asyncio.Queue()
        self._dedup: dict[str, datetime] = {}  # dedup_key → last_seen
        self._dead_letters: list[DeadLetterEntry] = []
        self._running = False
        self._worker_task: asyncio.Task[None] | None = None

    # ── subscription ──────────────────────────────────────────────────────────

    def subscribe(
        self,
        event_type: type[T],
        dedup_window: timedelta | None = None,
    ) -> Callable[[TypedHandler[T]], TypedHandler[T]]:
        """
        Decorator to register an async handler for an event type.

            @bus.subscribe(SignalDetectedEvent)
            async def my_handler(event: SignalDetectedEvent): ...
        """

        def decorator(fn: TypedHandler[T]) -> TypedHandler[T]:
            if not inspect.iscoroutinefunction(fn):
                raise TypeError(
                    f"Handler {fn.__name__!r} must be an async function. "
                    "Use `async def` or wrap a sync function with asyncio.to_thread."
                )
            self._handlers[event_type].append(fn)
            logger.debug("Subscribed %s → %s", event_type.__name__, fn.__name__)
            return fn

        return decorator

    def subscribe_handler(self, event_type: type[T], handler: TypedHandler[T]) -> None:
        """Programmatic subscription (no decorator syntax)."""
        if not inspect.iscoroutinefunction(handler):
            raise TypeError(f"Handler {handler.__name__!r} must be async.")
        self._handlers[event_type].append(handler)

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
            dedup_key:    Optional dedup key. If provided, duplicate events
                          within `dedup_window` are silently dropped.
                          Useful for signal spam prevention.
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
        if dedup_key:
            full_key = f"{type(event).__name__}:{dedup_key}"
            last_seen = self._dedup.get(full_key)
            if last_seen and datetime.utcnow() - last_seen < dedup_window:
                logger.debug(
                    "Dedup suppressed %s (key=%s, window=%s)",
                    type(event).__name__,
                    dedup_key,
                    dedup_window,
                )
                return False
            self._dedup[full_key] = datetime.utcnow()

        self._queue.put_nowait(event)
        logger.debug("Published %s (id=%s)", type(event).__name__, event.event_id)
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
            logger.warning("EventBus.start() called while already running.")
            return
        self._running = True
        self._worker_task = asyncio.create_task(self._worker(), name="event-bus-worker")
        logger.info("EventBus started.")

    async def stop(self) -> None:
        """Graceful shutdown: drain the queue then stop the worker."""
        self._running = False
        await self._queue.join()
        if self._worker_task:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
        logger.info("EventBus stopped. Dead letters: %d", len(self._dead_letters))

    async def _worker(self) -> None:
        while self._running or not self._queue.empty():
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except TimeoutError:
                continue
            await self._dispatch(event)
            self._queue.task_done()

    async def _dispatch(self, event: DomainEvent) -> None:
        handlers = self._handlers.get(type(event), [])
        if not handlers:
            # WARNING (was DEBUG): a published event with zero subscribers is
            # almost always a wiring bug — e.g. ProactiveWatchRequestedEvent
            # fired 3x/day for months while ProactiveWatchListener was never
            # instantiated, and nobody noticed because this was a debug log.
            logger.warning(
                "No handlers for %s — event dropped (check bootstrap wiring).",
                type(event).__name__,
            )
            return

        for handler in handlers:
            try:
                await handler(event)
            except Exception as exc:
                logger.exception(
                    "Handler %s failed for %s (id=%s): %s",
                    handler.__name__,
                    type(event).__name__,
                    event.event_id,
                    exc,
                )
                self._dead_letters.append(DeadLetterEntry(event, handler.__name__, exc))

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
            "dedup_cache_size": len(self._dedup),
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
            except Exception:  # noqa: BLE001 — never break the caller's commit
                logger.exception("publish_after_commit failed for %s", type(ev).__name__)

    def _after_rollback(sess: Any) -> None:
        dropped = sess.info.pop(_PENDING_KEY, [])
        if dropped:
            logger.info("publish_after_commit: dropped %d event(s) after rollback", len(dropped))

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
                logger.debug("spawn_after_commit: no running loop, skipped")
                continue
            _SPAWNED.add(task)
            task.add_done_callback(_SPAWNED.discard)

    def _after_rollback(sess: Any) -> None:
        sess.info.pop(_SPAWN_KEY, None)

    sa_event.listen(sync_session, "after_commit", _after_commit)
    sa_event.listen(sync_session, "after_rollback", _after_rollback)
