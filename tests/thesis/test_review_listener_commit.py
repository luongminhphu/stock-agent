"""S-01 regression: ThesisReviewListener must commit what the review wrote."""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

import src.thesis.review_service as review_service_mod
from src.platform.events import ThesisReviewRequestedEvent
from src.thesis.models import Thesis, ThesisStatus
from src.thesis.thesis_review_listener import ThesisReviewListener


class _FakeReviewService:
    """Mimics ReviewService: mutates through the session and only flushes."""

    def __init__(self, session, **_kwargs) -> None:
        self._session = session

    async def review_thesis(self, thesis_id: int, user_id: str):
        thesis = await self._session.get(Thesis, thesis_id)
        thesis.summary = "reviewed"
        await self._session.flush()
        return SimpleNamespace(verdict="BULLISH", confidence=0.9)


async def test_listener_commits_review_changes(engine, monkeypatch):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        t = Thesis(
            user_id="u1", ticker="FPT", title="t", summary="before", status=ThesisStatus.ACTIVE
        )
        s.add(t)
        await s.commit()
        thesis_id = t.id

    monkeypatch.setattr(review_service_mod, "ReviewService", _FakeReviewService)
    listener = ThesisReviewListener(session_factory=factory, review_agent=object())

    await listener._handle_review_requested(
        ThesisReviewRequestedEvent(thesis_id=str(thesis_id), symbol="FPT", reason="test")
    )

    async with factory() as s:
        summary = (
            await s.execute(select(Thesis.summary).where(Thesis.id == thesis_id))
        ).scalar_one()
    assert summary == "reviewed"
