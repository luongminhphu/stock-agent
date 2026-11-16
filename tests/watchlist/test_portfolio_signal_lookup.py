"""PortfolioSignalLookup — watchlist adapter behind portfolio.ports.SignalLookup."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.platform import bootstrap
from src.portfolio.ports import SignalLookup
from src.watchlist.models import SignalEvent
from src.watchlist.portfolio_signal_lookup import PortfolioSignalLookup


async def test_has_recent_breakout(session) -> None:
    now = datetime.now(UTC)
    session.add_all(
        [
            SignalEvent(
                event_id="e-breakout",
                user_id="u1",
                ticker="HPG",
                signal_type="BREAKOUT",
                occurred_at=now - timedelta(hours=2),
            ),
            SignalEvent(
                event_id="e-old",
                user_id="u1",
                ticker="VNM",
                signal_type="BREAKOUT",
                occurred_at=now - timedelta(hours=72),
            ),
        ]
    )
    await session.flush()

    lookup: SignalLookup = PortfolioSignalLookup()
    assert await lookup.has_recent_breakout(session, "hpg", hours=48, user_id="u1") is True
    assert await lookup.has_recent_breakout(session, "HPG", hours=48, user_id="u2") is False
    assert await lookup.has_recent_breakout(session, "VNM", hours=48, user_id="u1") is False


def test_bootstrap_builds_signal_lookup_lazily(monkeypatch) -> None:
    monkeypatch.setattr(bootstrap.container, "signal_lookup", None)
    assert isinstance(bootstrap.get_signal_lookup(), PortfolioSignalLookup)
