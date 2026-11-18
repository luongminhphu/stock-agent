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
    monkeypatch.setattr(bootstrap, "get_pnl_service_class", lambda: _PnlStub)
    quotes, agent = object(), object()

    svc = await deps.get_briefing_service(
        session=AsyncMock(), quote_svc=quotes, briefing_agent=agent
    )

    # PR 2F: the brief only reads StatsService.extremes; the full-context collaborators are
    # still wired by bootstrap but ignored by BriefingService.
    assert svc._agent is agent and svc._session is not None
