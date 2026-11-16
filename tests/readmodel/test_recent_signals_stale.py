"""D-20 — the staleness filter of grouped ``get_recent_signals`` runs in SQL.

It used to run in Python *after* ``LIMIT``: stale tickers (strong but old signals sort
first) used up the limit slots, so the feed returned fewer than ``limit`` tickers even
though fresh ones existed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.readmodel import dashboard_service as _mod
from src.readmodel.dashboard_service import DashboardService
from src.watchlist.models import SignalEvent

USER = "sig_user"


@pytest.fixture(autouse=True)
def _clear_cache():
    _mod._cache.invalidate_all()
    yield
    _mod._cache.invalidate_all()


def _sig(n: int, ticker: str, strength: float, age_days: float, stype: str = "breakout"):
    return SignalEvent(
        event_id=f"ev-{n}",
        user_id=USER,
        ticker=ticker,
        signal_type=stype,
        strength=strength,
        confidence=0.5,
        source="technical",
        occurred_at=datetime.now(UTC) - timedelta(days=age_days),
    )


async def test_stale_tickers_do_not_eat_the_limit(session):
    # Two stale tickers with the strongest signals (5 days old) …
    session.add_all([_sig(1, "AAA", 0.99, 5), _sig(2, "BBB", 0.98, 5)])
    # … and two fresh tickers with weaker ones.
    session.add_all(
        [
            _sig(3, "CCC", 0.50, 1),
            _sig(4, "CCC", 0.40, 0.5, stype="volume"),
            _sig(5, "DDD", 0.30, 1),
        ]
    )
    await session.flush()

    rows = await DashboardService(session).get_recent_signals(USER, limit=2, stale_days=3)

    # Before D-20: LIMIT 2 picked AAA, BBB, then the Python filter dropped both → [].
    assert [r["ticker"] for r in rows] == ["CCC", "DDD"]
    assert rows[0]["signal_types"] == ["breakout", "volume"]
    assert rows[0]["count"] == 2


async def test_stale_days_zero_keeps_old_tickers(session):
    session.add_all([_sig(1, "AAA", 0.99, 5), _sig(2, "CCC", 0.50, 1)])
    await session.flush()

    rows = await DashboardService(session).get_recent_signals(USER, limit=5, stale_days=0)

    assert [r["ticker"] for r in rows] == ["AAA", "CCC"]
