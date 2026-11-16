"""A-23 — record_execution_signal is idempotent on (user_id, source_ref, action)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from src.platform.db import AsyncSessionLocal
from src.thesis.decision_service import DecisionService
from src.thesis.models import DecisionLog, Thesis, ThesisStatus


async def _seed_thesis() -> None:
    async with AsyncSessionLocal() as s:
        s.add(Thesis(user_id="u-sig", ticker="HPG", title="t", status=ThesisStatus.ACTIVE))
        await s.commit()


async def _count() -> int:
    async with AsyncSessionLocal() as s:
        return (await s.execute(select(func.count()).select_from(DecisionLog))).scalar_one()


async def _signal(action: str, source_ref: str | None) -> DecisionLog | None:
    async with AsyncSessionLocal() as s:
        return await DecisionService(s).record_execution_signal(
            user_id="u-sig", ticker="hpg", action=action, source_ref=source_ref
        )


@pytest.mark.anyio
async def test_same_source_ref_and_action_is_recorded_once() -> None:
    await _seed_thesis()
    first = await _signal("bought", "discord:111")
    again = await _signal("buy", "discord:111")  # reaction removed and re-added

    assert first is not None and again is not None
    assert again.id == first.id
    assert first.source_ref == "discord:111"
    assert await _count() == 1


@pytest.mark.anyio
async def test_different_action_or_ref_creates_new_rows() -> None:
    await _seed_thesis()
    await _signal("bought", "discord:111")
    await _signal("sold", "discord:111")
    await _signal("bought", "discord:222")
    assert await _count() == 3


@pytest.mark.anyio
async def test_without_source_ref_never_dedupes() -> None:
    await _seed_thesis()
    await _signal("bought", None)
    await _signal("bought", None)
    assert await _count() == 2
