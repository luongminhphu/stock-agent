"""D-07 — deleting a thesis keeps its decision journal (thesis_id becomes NULL)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from src.platform.db import AsyncSessionLocal
from src.thesis.models import (
    DecisionLog,
    DecisionType,
    ReviewVerdict,
    Thesis,
    ThesisReview,
    ThesisStatus,
)
from src.thesis.service import ThesisService

pytestmark = pytest.mark.anyio


async def _seed() -> int:
    async with AsyncSessionLocal() as s:
        t = Thesis(user_id="u-del", ticker="HPG", title="t", status=ThesisStatus.ACTIVE)
        s.add(t)
        await s.flush()
        s.add_all(
            [
                DecisionLog(
                    thesis_id=t.id,
                    user_id="u-del",
                    ticker="HPG",
                    decision_type=DecisionType.BUY,
                    rationale=f"r{i}",
                    key_lesson="giữ kỷ luật" if i == 0 else None,
                )
                for i in range(2)
            ]
            + [
                ThesisReview(
                    thesis_id=t.id,
                    verdict=ReviewVerdict.BULLISH,
                    confidence=0.7,
                    reasoning="x",
                )
            ]
        )
        await s.commit()
        return t.id


async def test_delete_thesis_keeps_decision_logs_with_null_thesis() -> None:
    tid = await _seed()

    async with AsyncSessionLocal() as s:
        await ThesisService(s).delete(tid, "u-del")
        await s.commit()

    async with AsyncSessionLocal() as s:
        assert await s.get(Thesis, tid) is None
        logs = (await s.execute(select(DecisionLog).order_by(DecisionLog.id))).scalars().all()
        reviews = (await s.execute(select(ThesisReview))).scalars().all()
    assert [(log.thesis_id, log.rationale, log.key_lesson) for log in logs] == [
        (None, "r0", "giữ kỷ luật"),
        (None, "r1", None),
    ]
    assert reviews == []  # owned children still cascade


async def test_delete_with_journal_loaded_in_session_also_keeps_it() -> None:
    tid = await _seed()
    async with AsyncSessionLocal() as s:
        svc = ThesisService(s)
        thesis = await svc.get(tid, "u-del")
        await s.refresh(thesis, ["decision_logs"])
        assert len(thesis.decision_logs) == 2
        await svc.delete(tid, "u-del")
        await s.commit()

    async with AsyncSessionLocal() as s:
        thesis_ids = (await s.execute(select(DecisionLog.thesis_id))).scalars().all()
    assert thesis_ids == [None, None]
