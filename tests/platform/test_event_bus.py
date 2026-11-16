"""EventBus hardening (S-03): dedup after delivery, bounded dead letters, handler timeout."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from src.platform.event_bus import EventBus
from src.platform.events import DomainEvent


@dataclass(frozen=True)
class _Ping(DomainEvent):
    n: int = 0


async def _drain(bus: EventBus) -> None:
    """Deliver everything currently queued without starting the background worker."""
    while not bus._queue.empty():
        event, key = bus._queue.get_nowait()
        bus._settle_dedup(key, await bus._dispatch(event))
        bus._queue.task_done()


async def test_dedup_recorded_only_after_successful_delivery() -> None:
    bus = EventBus()
    calls: list[int] = []
    fail = {"on": True}

    async def handler(ev: _Ping) -> None:
        calls.append(ev.n)
        if fail["on"]:
            raise RuntimeError("discord down")

    bus.subscribe_handler(_Ping, handler)

    assert await bus.publish(_Ping(n=1), dedup_key="k") is True
    # Still queued → a duplicate burst collapses to one delivery.
    assert await bus.publish(_Ping(n=2), dedup_key="k") is False
    await _drain(bus)
    assert calls == [1]

    # Delivery failed → the key was NOT recorded, so a retry goes through.
    fail["on"] = False
    assert await bus.publish(_Ping(n=3), dedup_key="k") is True
    await _drain(bus)
    assert calls == [1, 3]

    # Delivered → now suppressed inside the window.
    assert await bus.publish(_Ping(n=4), dedup_key="k") is False
    assert bus.stats()["dedup_suppressed"] == 2


async def test_event_without_handlers_does_not_record_dedup() -> None:
    bus = EventBus()
    assert await bus.publish(_Ping(), dedup_key="k") is True
    await _drain(bus)
    assert await bus.publish(_Ping(), dedup_key="k") is True
    assert bus.stats()["no_handler"] == 1


async def test_dead_letters_are_bounded_and_counted() -> None:
    bus = EventBus(dead_letter_max=3)

    async def boom(ev: _Ping) -> None:
        raise ValueError(f"bad {ev.n}")

    bus.subscribe_handler(_Ping, boom)
    for i in range(5):
        await bus.publish(_Ping(n=i))
    await _drain(bus)

    letters = bus.dead_letters
    assert len(letters) == 3
    assert [e.event.n for e in letters] == [2, 3, 4]  # oldest dropped first
    stats = bus.stats()
    assert stats["dead_letter_count"] == 3
    assert stats["dead_letter_total"] == 5
    assert stats["handler_failures"] == 5
    assert bus.clear_dead_letters() == 3
    assert bus.dead_letters == []


async def test_slow_handler_times_out_without_blocking_others() -> None:
    bus = EventBus(handler_timeout_s=5.0)
    seen: list[str] = []

    async def slow(ev: _Ping) -> None:
        await asyncio.sleep(10)
        seen.append("slow")

    async def fast(ev: _Ping) -> None:
        seen.append("fast")

    bus.subscribe_handler(_Ping, slow, timeout=0.05)
    bus.subscribe_handler(_Ping, fast)
    await bus.publish(_Ping(), dedup_key="t")
    await _drain(bus)

    assert seen == ["fast"]
    [letter] = bus.dead_letters
    assert isinstance(letter.error, TimeoutError)
    assert "slow" in letter.handler_name
    assert bus.stats()["handler_timeouts"] == 1
    # Partial failure is not a successful delivery: the key stays retryable.
    assert await bus.publish(_Ping(), dedup_key="t") is True


async def test_failing_subscriber_does_not_affect_others_with_worker() -> None:
    bus = EventBus()
    seen: list[int] = []

    async def bad(ev: _Ping) -> None:
        raise RuntimeError("x")

    async def good(ev: _Ping) -> None:
        seen.append(ev.n)

    bus.subscribe_handler(_Ping, bad)
    bus.subscribe_handler(_Ping, good)
    await bus.start()
    await bus.publish(_Ping(n=1))
    await bus.publish(_Ping(n=2))
    await bus.stop()

    assert seen == [1, 2]
    assert bus.stats()["dead_letter_total"] == 2
    assert bus.stats()["running"] is False
