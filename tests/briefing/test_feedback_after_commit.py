"""A-02 — BriefFeedbackRecordedEvent is only published once the feedback is committed."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.briefing.service import BriefingService
from src.platform.db import AsyncSessionLocal
from src.platform.event_bus import EventBus


@pytest.mark.anyio
@pytest.mark.parametrize("commit", [True, False])
async def test_feedback_event_follows_the_transaction(commit: bool) -> None:
    bus = EventBus()
    with patch("src.platform.event_bus.get_event_bus", return_value=bus):
        async with AsyncSessionLocal() as s:
            svc = BriefingService(s, briefing_agent=MagicMock(), watchlist_service=MagicMock())
            svc._repo.save_feedback = _noop  # type: ignore[method-assign]
            await svc.record_feedback(brief_snapshot_id=1, user_id="u", outcome="acted")
            assert bus._queue.qsize() == 0
            if commit:
                await s.commit()
            else:
                await s.rollback()
    assert bus._queue.qsize() == (1 if commit else 0)


async def _noop(*_a, **_k) -> None:
    return None
