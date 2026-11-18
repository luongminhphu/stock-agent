"""A-22: one BriefingService factory in platform.bootstrap shared by api and bot.

PR 2F: the brief only reads the watchlist and ``StatsService.extremes``; the factory no
longer builds the P&L / thesis / lessons / investor-profile collaborators.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

import src.ai.memory.investor_profile as profile_module
import src.thesis.service as thesis_module
from src.platform import bootstrap


def _fail(*_args: object, **_kwargs: object) -> object:
    raise AssertionError("dropped collaborator must not be built")


@pytest.fixture()
def no_legacy_collaborators(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(bootstrap, "get_pnl_service_class", _fail)
    monkeypatch.setattr(bootstrap, "get_quote_service", _fail)
    monkeypatch.setattr(thesis_module, "ThesisService", _fail)
    monkeypatch.setattr(profile_module, "InvestorProfileService", _fail)


@pytest.mark.parametrize("full_context", [True, False])
def test_builds_without_dropped_collaborators(no_legacy_collaborators, full_context) -> None:  # type: ignore[no-untyped-def]
    session, quotes, agent = AsyncMock(), object(), object()

    svc = bootstrap.build_briefing_service(
        session, quote_service=quotes, briefing_agent=agent, full_context=full_context
    )

    assert svc._session is session and svc._agent is agent
    assert svc._watchlist_service is not None


def test_wires_bootstrapped_stats_service(monkeypatch, no_legacy_collaborators) -> None:  # type: ignore[no-untyped-def]
    stats = object()
    monkeypatch.setattr(bootstrap.container, "stats_service", stats)

    svc = bootstrap.build_briefing_service(AsyncMock(), briefing_agent=object())

    assert svc._stats_service is stats


def test_defaults_to_bootstrapped_agent(monkeypatch, no_legacy_collaborators) -> None:  # type: ignore[no-untyped-def]
    agent = object()
    monkeypatch.setattr(bootstrap, "get_briefing_agent", lambda: agent)

    svc = bootstrap.build_briefing_service(AsyncMock())

    assert svc._agent is agent
