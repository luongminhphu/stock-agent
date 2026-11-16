"""D-31 (watchlist) — N+1 loops replaced by one query; same results.

- ``SignalEventRepository.tickers_with_recent_signal`` (used by the scan's
  prior_risk_map) answers exactly like ``has_recent_signal`` called per ticker.
- ``AlertService.reactivate_cooled_down`` reactivates the same alerts with one query
  for all condition types.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.watchlist.alert_service import AlertService
from src.watchlist.models import Alert, AlertConditionType, AlertStatus, SignalEvent
from src.watchlist.repository import SignalEventRepository

USER = "d31_user"


def _sig(n: int, ticker: str, stype: str, hours_ago: float, user: str = USER) -> SignalEvent:
    return SignalEvent(
        event_id=f"d31-{n}",
        user_id=user,
        ticker=ticker,
        signal_type=stype,
        strength=0.5,
        confidence=0.5,
        source="technical",
        occurred_at=datetime.now(UTC) - timedelta(hours=hours_ago),
    )


async def test_bulk_recent_signal_matches_per_ticker(session: AsyncSession) -> None:
    session.add_all(
        [
            _sig(1, "HPG", "RISK_SPIKE", 2),  # yes
            _sig(2, "VCB", "RISK_SPIKE", 30),  # too old
            _sig(3, "FPT", "BREAKOUT", 1),  # other type
            _sig(4, "MWG", "RISK_SPIKE", 1, user="other"),  # other user
            _sig(5, "SSI", "RISK_SPIKE", 23),  # yes
            _sig(6, "SSI", "RISK_SPIKE", 3),  # duplicate ticker
        ]
    )
    await session.flush()
    repo = SignalEventRepository(session)
    tickers = ["HPG", "vcb", "FPT", "MWG", "SSI", "ACB"]

    for user in (USER, None):
        per_ticker = {
            t.upper()
            for t in tickers
            if await repo.has_recent_signal(t, "RISK_SPIKE", hours=24, user_id=user)
        }
        bulk = await repo.tickers_with_recent_signal(tickers, "RISK_SPIKE", hours=24, user_id=user)
        assert bulk == per_ticker

    assert await repo.tickers_with_recent_signal(tickers, "RISK_SPIKE", user_id=USER) == {
        "HPG",
        "SSI",
    }
    assert await repo.tickers_with_recent_signal([], "RISK_SPIKE", user_id=USER) == set()


def _alert(ticker: str, ctype: AlertConditionType, hours_ago: float | None, **kw) -> Alert:
    return Alert(
        user_id=kw.pop("user_id", USER),
        ticker=ticker,
        condition_type=ctype,
        threshold=1.0,
        status=kw.pop("status", AlertStatus.TRIGGERED),
        triggered_at=None if hours_ago is None else datetime.now(UTC) - timedelta(hours=hours_ago),
        **kw,
    )


async def test_reactivate_cooled_down_same_alerts(session: AsyncSession) -> None:
    up = AlertConditionType.CHANGE_PCT_UP  # default cooldown 4h
    down = AlertConditionType.CHANGE_PCT_DOWN  # 4h
    vol = AlertConditionType.VOLUME_SPIKE  # 24h
    alerts = {
        "up_cooled": _alert("AAA", up, 5),
        "up_hot": _alert("AAB", up, 1),
        "down_cooled": _alert("AAC", down, 10),
        "vol_hot": _alert("AAD", vol, 10),
        "vol_cooled": _alert("AAE", vol, 30),
        "vol_override": _alert("AAF", vol, 10, effective_cooldown_hours=2),
        "up_override_hot": _alert("AAG", up, 5, effective_cooldown_hours=48),
        "price_type": _alert("AAH", AlertConditionType.PRICE_ABOVE, 100),  # not eligible
        "active": _alert("AAI", up, 100, status=AlertStatus.ACTIVE),
        "no_ts": _alert("AAJ", up, None),
        "other_user": _alert("AAK", up, 100, user_id="other"),
    }
    session.add_all(alerts.values())
    await session.flush()

    reactivated = await AlertService(session).reactivate_cooled_down(USER)

    expected = {"up_cooled", "down_cooled", "vol_cooled", "vol_override"}
    assert {a.id for a in reactivated} == {alerts[k].id for k in expected}
    # Order as before: grouped by condition type (UP, DOWN, VOLUME_SPIKE).
    assert [a.condition_type for a in reactivated] == [up, down, vol, vol]
    for key, alert in alerts.items():
        if key in expected:
            assert alert.status == AlertStatus.ACTIVE
            assert alert.triggered_at is None and alert.triggered_price is None
        elif key != "active":
            assert alert.status == AlertStatus.TRIGGERED
