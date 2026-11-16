"""A-22: one BriefingService factory in platform.bootstrap shared by api and bot."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.platform import bootstrap


class _PnlStub:
    def __init__(self, session, quote_service) -> None:  # type: ignore[no-untyped-def]
        self.session = session
        self.quote_service = quote_service


@pytest.fixture()
def pnl_class(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(bootstrap, "get_pnl_service_class", lambda: _PnlStub)


def test_reduced_wiring_matches_legacy_api(pnl_class) -> None:  # type: ignore[no-untyped-def]
    session, quotes, agent = AsyncMock(), object(), object()

    svc = bootstrap.build_briefing_service(
        session, quote_service=quotes, briefing_agent=agent, full_context=False
    )

    assert svc._session is session and svc._quote_service is quotes and svc._agent is agent
    assert svc._watchlist_service is not None
    assert svc._pnl_service is None and svc._thesis_service is None
    assert svc._lesson_service is None and svc._investor_profile_service is None


def test_full_wiring_matches_bot_cog(pnl_class) -> None:  # type: ignore[no-untyped-def]
    from src.ai.memory.investor_profile import InvestorProfileService
    from src.ai.memory.lesson_service import LessonService
    from src.thesis.service import ThesisService

    session, quotes, agent = AsyncMock(), object(), object()

    svc = bootstrap.build_briefing_service(session, quote_service=quotes, briefing_agent=agent)

    assert isinstance(svc._pnl_service, _PnlStub) and svc._pnl_service.quote_service is quotes
    assert isinstance(svc._thesis_service, ThesisService)
    assert svc._lesson_service is LessonService
    assert isinstance(svc._investor_profile_service, InvestorProfileService)


def test_defaults_to_bootstrapped_singletons(monkeypatch, pnl_class) -> None:  # type: ignore[no-untyped-def]
    quotes, agent = object(), object()
    monkeypatch.setattr(bootstrap, "get_quote_service", lambda: quotes)
    monkeypatch.setattr(bootstrap, "get_briefing_agent", lambda: agent)

    svc = bootstrap.build_briefing_service(AsyncMock(), full_context=False)

    assert svc._quote_service is quotes and svc._agent is agent
