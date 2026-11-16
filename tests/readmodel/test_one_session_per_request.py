"""D-22 — one DB session per request, and no transaction held across quote I/O.

- AttentionService and DashboardService.get_scan_latest run on the injected session
  instead of opening a second pooled connection (AsyncSessionLocal).
- Enrichment helpers read the DB first and end the read transaction before the network
  quote fetch, so the connection is not "idle in transaction" during it.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.readmodel import attention_service as attention_mod
from src.readmodel import dashboard_service as dashboard_mod
from src.readmodel import enrichment
from src.readmodel.attention_service import AttentionService
from src.readmodel.dashboard_service import DashboardService
from src.watchlist.models import Alert, AlertConditionType, AlertStatus, WatchlistScan

USER = "one_session_user"


@pytest.fixture(autouse=True)
def _clear_caches():
    attention_mod._cache.invalidate_all()
    dashboard_mod._cache.invalidate_all()
    yield
    attention_mod._cache.invalidate_all()
    dashboard_mod._cache.invalidate_all()


def _no_second_session(*_a, **_k):
    raise AssertionError("opened a second session although one was injected")


async def test_attention_uses_injected_session(session: AsyncSession, monkeypatch) -> None:
    monkeypatch.setattr(attention_mod, "AsyncSessionLocal", _no_second_session)
    session.add(
        Alert(
            user_id=USER,
            ticker="HPG",
            condition_type=AlertConditionType.PRICE_ABOVE,
            threshold=30.0,
            status=AlertStatus.TRIGGERED,
            triggered_at=datetime.now(UTC),
        )
    )
    await session.flush()

    panel = await DashboardService(session).get_attention_needed(USER)

    assert [(i.kind, i.ticker) for i in panel.items] == [("triggered_alert", "HPG")]


async def test_attention_without_session_keeps_own_session(session: AsyncSession) -> None:
    # Callers without a request session (screen panels, jobs) still work.
    panel = await AttentionService().get_attention_needed(USER)
    assert panel.items == []


async def test_scan_latest_uses_injected_session(session: AsyncSession) -> None:
    session.add(
        WatchlistScan(
            user_id=USER, summary='{"market_bias": "BULLISH"}', scanned_at=datetime.now(UTC)
        )
    )
    await session.flush()

    snap = await DashboardService(session).get_scan_latest(USER)

    assert snap is not None and snap["market_bias"] == "BULLISH"


async def test_quotes_fetched_outside_db_transaction(session: AsyncSession, monkeypatch) -> None:
    seen: list[bool] = []

    async def _fake_prices(tickers: list[str], _quote_service: object) -> dict[str, float]:
        seen.append(session.in_transaction())
        return {t: 10.0 for t in tickers}

    monkeypatch.setattr(enrichment, "build_price_map", _fake_prices)

    price_map, position_map = await enrichment.fetch_price_and_position(
        session, USER, ["HPG"], object()
    )

    assert price_map == {"HPG": 10.0}
    assert position_map == {}
    assert seen == [False]


async def test_end_read_transaction_is_noop_inside_savepoint(session: AsyncSession) -> None:
    async with session.begin_nested():
        await enrichment.end_read_transaction(session)
        assert session.in_nested_transaction()
