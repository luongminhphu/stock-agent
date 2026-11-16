"""S-13 — replay claims lesson work idempotently and retries failed AI lessons."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from src.platform.db import AsyncSessionLocal
from src.thesis.decision_replay_scheduler import DecisionReplayScheduler
from src.thesis.decision_service import REPLAY_MAX_ATTEMPTS, DecisionService
from src.thesis.models import DecisionLog, DecisionType, OutcomeVerdict


class _Agent:
    def __init__(self, result: Any) -> None:
        self.calls: list[int] = []
        self._result = result

    async def analyze(self, ctx: Any, **_: Any) -> Any:
        self.calls.append(ctx.decision_id)
        return self._result


async def _seed(*, evaluated: bool = True, status: str = "pending", **kw: Any) -> int:
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as s:
        row = DecisionLog(
            user_id="u-replay",
            ticker="HPG",
            decision_type=DecisionType.BUY,
            decision_at=now - timedelta(days=40),
            price_at_decision=25000.0,
            rationale="test",
            review_horizon_days=30,
            outcome_price=27000.0 if evaluated else None,
            outcome_pnl_pct=8.0 if evaluated else None,
            outcome_evaluated_at=now - timedelta(hours=1) if evaluated else None,
            outcome_verdict=OutcomeVerdict.CORRECT if evaluated else None,
            lesson_status=status,
            **kw,
        )
        s.add(row)
        await s.commit()
        return row.id


async def _run(agent: Any) -> list[Any]:
    async with AsyncSessionLocal() as s:
        return await DecisionReplayScheduler(DecisionService(s, replay_agent=agent)).run_pending()


async def _row(decision_id: int) -> DecisionLog:
    async with AsyncSessionLocal() as s:
        row = await s.get(DecisionLog, decision_id)
        assert row is not None
        return row


@pytest.mark.anyio
async def test_filler_evaluated_row_gets_lesson_once() -> None:
    did = await _seed()
    agent = _Agent(SimpleNamespace(key_lesson="Giữ kỷ luật", pattern_detected="patience"))

    first = await _run(agent)
    second = await _run(agent)

    assert [e.decision_id for e in first] == [did]
    assert second == []
    assert agent.calls == [did]  # no double AI spend
    row = await _row(did)
    assert (row.lesson_status, row.key_lesson, row.lesson_attempts) == ("done", "Giữ kỷ luật", 1)


@pytest.mark.anyio
async def test_failed_ai_is_retried_then_given_up() -> None:
    did = await _seed()
    agent = _Agent(None)  # ReplayAgent swallows errors and returns None

    for _ in range(REPLAY_MAX_ATTEMPTS + 2):
        await _run(agent)

    assert agent.calls == [did] * REPLAY_MAX_ATTEMPTS
    row = await _row(did)
    assert (row.lesson_status, row.lesson_attempts, row.key_lesson) == (
        "failed",
        REPLAY_MAX_ATTEMPTS,
        None,
    )


@pytest.mark.anyio
async def test_claimed_row_is_not_claimed_again() -> None:
    did = await _seed()
    async with AsyncSessionLocal() as s:
        claimed = await DecisionService(s).claim_pending_replays()
    assert [r.id for r in claimed] == [did]

    agent = _Agent(SimpleNamespace(key_lesson="x", pattern_detected=None))
    assert await _run(agent) == []  # a concurrent run sees 'running' and skips
    assert agent.calls == []


@pytest.mark.anyio
async def test_stale_claim_is_reclaimed() -> None:
    did = await _seed(status="running", lesson_claimed_at=datetime.now(UTC) - timedelta(hours=2))
    agent = _Agent(SimpleNamespace(key_lesson="x", pattern_detected=None))
    assert [e.decision_id for e in await _run(agent)] == [did]


@pytest.mark.anyio
async def test_not_due_and_legacy_rows_are_ignored() -> None:
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as s:
        s.add(
            DecisionLog(
                user_id="u-replay",
                ticker="FPT",
                decision_type=DecisionType.BUY,
                decision_at=now - timedelta(days=2),
                rationale="not due",
                review_horizon_days=30,
            )
        )
        await s.commit()
    await _seed(status="skipped")
    agent = _Agent(SimpleNamespace(key_lesson="x", pattern_detected=None))
    assert await _run(agent) == []
    assert agent.calls == []


@pytest.mark.anyio
async def test_no_agent_keeps_lesson_owed_without_counting() -> None:
    did = await _seed()
    assert await _run(None) == []
    row = await _row(did)
    assert (row.lesson_status, row.lesson_attempts) == ("pending", 0)
