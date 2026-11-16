"""ThesisReviewListener writes the invalidation alert to the outbox with the review (§3.2)."""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

import src.thesis.review_service as review_service_mod
from src.platform.events import ThesisReviewRequestedEvent
from src.platform.outbox import OutboxMessage
from src.thesis.models import Thesis, ThesisStatus
from src.thesis.notifications import THESIS_INVALIDATED_KIND
from src.thesis.thesis_review_listener import ThesisReviewListener


def _fake_service(verdict: str, confidence: float, fail_after_write: bool = False):
    class _FakeReviewService:
        def __init__(self, session, **_kwargs) -> None:
            self._session = session

        async def review_thesis(self, thesis_id: int, user_id: str):
            thesis = await self._session.get(Thesis, thesis_id)
            thesis.summary = "reviewed"
            await self._session.flush()
            if fail_after_write:
                raise RuntimeError("AI exploded")
            return SimpleNamespace(
                id=77, verdict=verdict, confidence=confidence, reasoning="Margin collapse"
            )

    return _FakeReviewService


async def _setup(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        t = Thesis(
            user_id="u1", ticker="FPT", title="t", summary="before", status=ThesisStatus.ACTIVE
        )
        s.add(t)
        await s.commit()
        return factory, t.id


async def _outbox(factory) -> list[OutboxMessage]:
    async with factory() as s:
        return list((await s.execute(select(OutboxMessage))).scalars())


async def _summary(factory, thesis_id: int) -> str:
    async with factory() as s:
        return (await s.execute(select(Thesis.summary).where(Thesis.id == thesis_id))).scalar_one()


async def _review(factory, thesis_id: int) -> None:
    listener = ThesisReviewListener(session_factory=factory, review_agent=object())
    await listener._handle_review_requested(
        ThesisReviewRequestedEvent(thesis_id=str(thesis_id), symbol="FPT", reason="test")
    )


async def test_invalidating_review_commits_outbox_row_with_review(engine, monkeypatch):
    factory, thesis_id = await _setup(engine)
    monkeypatch.setattr(review_service_mod, "ReviewService", _fake_service("INVALIDATED", 1.0))

    await _review(factory, thesis_id)
    await _review(factory, thesis_id)  # same hour → deduplicated by (kind, dedup_key)

    assert await _summary(factory, thesis_id) == "reviewed"
    [row] = await _outbox(factory)
    assert row.kind == THESIS_INVALIDATED_KIND
    assert row.dedup_key.startswith(f"{thesis_id}:")
    assert row.payload == {
        "thesis_id": str(thesis_id),
        "review_id": 77,
        "symbol": "FPT",
        "trigger_description": "Margin collapse",
        "invalidation_score": 0.9,
    }
    assert row.sent_at is None


async def test_healthy_review_writes_no_outbox_row(engine, monkeypatch):
    factory, thesis_id = await _setup(engine)
    monkeypatch.setattr(review_service_mod, "ReviewService", _fake_service("BULLISH", 0.9))
    await _review(factory, thesis_id)
    assert await _outbox(factory) == []


async def test_failed_review_rolls_back_and_leaves_no_outbox_row(engine, monkeypatch):
    factory, thesis_id = await _setup(engine)
    monkeypatch.setattr(
        review_service_mod,
        "ReviewService",
        _fake_service("INVALIDATED", 1.0, fail_after_write=True),
    )
    await _review(factory, thesis_id)
    assert await _summary(factory, thesis_id) == "before"
    assert await _outbox(factory) == []
