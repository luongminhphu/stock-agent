"""Transactional outbox: enqueue in the caller's transaction, deliver with backoff."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.platform.outbox import (
    MAX_ATTEMPTS,
    OutboxMessage,
    backoff_for,
    enqueue_outbox,
    run_outbox_once,
)


def _factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


async def _rows(factory) -> list[OutboxMessage]:
    async with factory() as s:
        return list((await s.execute(select(OutboxMessage).order_by(OutboxMessage.id))).scalars())


async def _make_due(factory) -> None:
    """Pretend the backoff elapsed."""
    past = dt.datetime.now(tz=dt.UTC) - dt.timedelta(seconds=1)
    async with factory() as s:
        await s.execute(update(OutboxMessage).values(available_at=past))
        await s.commit()


async def test_enqueue_is_idempotent_on_kind_and_dedup_key(engine):
    factory = _factory(engine)
    async with factory() as s:
        assert await enqueue_outbox(s, "discord.test", "k1", {"n": 1}) is True
        assert await enqueue_outbox(s, "discord.test", "k1", {"n": 2}) is False
        assert await enqueue_outbox(s, "discord.other", "k1", {"n": 3}) is True
        await s.commit()
    async with factory() as s:  # a later transaction cannot duplicate it either
        assert await enqueue_outbox(s, "discord.test", "k1", {"n": 4}) is False
        await s.commit()

    rows = await _rows(factory)
    assert [(r.kind, r.payload["n"]) for r in rows] == [("discord.test", 1), ("discord.other", 3)]
    assert all(r.sent_at is None and r.attempts == 0 for r in rows)


async def test_rollback_leaves_no_outbox_row(engine):
    factory = _factory(engine)
    async with factory() as s:
        await s.execute(text("SELECT 1"))
        await enqueue_outbox(s, "discord.test", "k1", {"n": 1})
        await s.rollback()
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "k2", {"n": 2})
        # closed without commit → discarded as well
    assert await _rows(factory) == []


async def test_worker_delivers_and_marks_sent(engine):
    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {"n": 1})
        await enqueue_outbox(s, "discord.test", "b", {"n": 2})
        await s.commit()

    seen: list[dict[str, Any]] = []

    async def handler(payload: dict[str, Any]) -> None:
        seen.append(payload)

    stats = await run_outbox_once(factory, {"discord.test": handler})
    assert stats == {"sent": 2, "failed": 0, "gave_up": 0}
    assert seen == [{"n": 1}, {"n": 2}]
    rows = await _rows(factory)
    assert all(r.sent_at is not None and r.attempts == 1 and r.last_error is None for r in rows)

    # Already sent → nothing to do on the next round.
    assert await run_outbox_once(factory, {"discord.test": handler}) == {
        "sent": 0,
        "failed": 0,
        "gave_up": 0,
    }
    assert len(seen) == 2


async def test_worker_failure_backs_off_and_retries(engine):
    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {"n": 1})
        await s.commit()

    calls = {"n": 0}

    async def flaky(payload: dict[str, Any]) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("discord 503 token=test-key-should-not-matter")

    before = dt.datetime.now(tz=dt.UTC)
    assert (await run_outbox_once(factory, {"discord.test": flaky}))["failed"] == 1
    [row] = await _rows(factory)
    assert row.sent_at is None and row.attempts == 1
    assert row.last_error is not None and row.last_error.startswith("RuntimeError: discord 503")
    assert len(row.last_error) <= 300
    available = row.available_at.replace(tzinfo=dt.UTC)  # SQLite returns naive UTC
    assert available >= before + backoff_for(1) - dt.timedelta(seconds=1)

    # Not due yet → the worker leaves it alone.
    assert (await run_outbox_once(factory, {"discord.test": flaky}))["sent"] == 0
    assert calls["n"] == 1

    await _make_due(factory)
    assert (await run_outbox_once(factory, {"discord.test": flaky}))["sent"] == 1
    [row] = await _rows(factory)
    assert row.sent_at is not None and row.attempts == 2 and row.last_error is None


async def test_backoff_is_exponential_and_capped():
    assert backoff_for(1) == dt.timedelta(seconds=30)
    assert backoff_for(2) == dt.timedelta(seconds=60)
    assert backoff_for(3) == dt.timedelta(seconds=120)
    assert backoff_for(30) == dt.timedelta(hours=1)


async def test_worker_gives_up_after_max_attempts(engine):
    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {"n": 1})
        await s.commit()

    async def broken(payload: dict[str, Any]) -> None:
        raise ValueError("nope")

    outcomes = []
    for _ in range(MAX_ATTEMPTS + 2):
        await _make_due(factory)
        outcomes.append(await run_outbox_once(factory, {"discord.test": broken}))
    assert sum(o["failed"] for o in outcomes) == MAX_ATTEMPTS - 1
    assert sum(o["gave_up"] for o in outcomes) == 1
    [row] = await _rows(factory)
    assert row.attempts == MAX_ATTEMPTS and row.sent_at is None


async def test_one_failing_row_does_not_block_others(engine):
    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "bad", {"ok": False})
        await enqueue_outbox(s, "discord.test", "good", {"ok": True})
        await s.commit()

    async def handler(payload: dict[str, Any]) -> None:
        if not payload["ok"]:
            raise RuntimeError("bad row")

    assert await run_outbox_once(factory, {"discord.test": handler}) == {
        "sent": 1,
        "failed": 1,
        "gave_up": 0,
    }


async def test_worker_skips_kinds_without_handler(engine):
    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.unwired", "a", {})
        await s.commit()

    async def handler(payload: dict[str, Any]) -> None:  # pragma: no cover
        raise AssertionError("must not be called")

    assert (await run_outbox_once(factory, {"discord.test": handler}))["sent"] == 0
    assert (await run_outbox_once(factory, {}))["sent"] == 0
    [row] = await _rows(factory)
    assert row.attempts == 0 and row.sent_at is None


async def test_handler_timeout_counts_as_failure(engine):
    import asyncio

    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {})
        await s.commit()

    async def hang(payload: dict[str, Any]) -> None:
        await asyncio.sleep(5)

    stats = await run_outbox_once(factory, {"discord.test": hang}, handler_timeout_s=0.05)
    assert stats["failed"] == 1
    [row] = await _rows(factory)
    assert row.last_error == "TimeoutError"


async def test_last_error_never_stores_configured_secrets(engine):
    from src.platform.config import settings

    secret = settings.discord_token
    secret = secret.get_secret_value() if hasattr(secret, "get_secret_value") else str(secret)
    assert len(secret) >= 8  # conftest pins DISCORD_TOKEN=test-token

    factory = _factory(engine)
    async with factory() as s:
        await enqueue_outbox(s, "discord.test", "a", {})
        await s.commit()

    async def leaky(payload: dict[str, Any]) -> None:
        raise RuntimeError(f"401 for Authorization: Bot {secret}")

    await run_outbox_once(factory, {"discord.test": leaky})
    [row] = await _rows(factory)
    assert row.last_error is not None
    assert secret not in row.last_error and "***" in row.last_error
