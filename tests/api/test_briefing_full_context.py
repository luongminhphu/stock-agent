"""Q6 / A-22: briefs generated through the API use the full context, like the bot."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.api import deps
from src.platform import bootstrap


class _PnlStub:
    def __init__(self, session, quote_service) -> None:  # type: ignore[no-untyped-def]
        self.quote_service = quote_service


@pytest.mark.asyncio
async def test_api_briefing_service_has_full_context(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.ai.memory.investor_profile import InvestorProfileService
    from src.ai.memory.lesson_service import LessonService
    from src.thesis.service import ThesisService

    monkeypatch.setattr(bootstrap, "get_pnl_service_class", lambda: _PnlStub)
    quotes, agent = object(), object()

    svc = await deps.get_briefing_service(
        session=AsyncMock(), quote_svc=quotes, briefing_agent=agent
    )

    assert svc._quote_service is quotes and svc._agent is agent
    assert isinstance(svc._pnl_service, _PnlStub) and svc._pnl_service.quote_service is quotes
    assert isinstance(svc._thesis_service, ThesisService)
    assert svc._lesson_service is LessonService
    assert isinstance(svc._investor_profile_service, InvestorProfileService)
