"""D-18 — verdict accuracy pinned on a fixed fixture before the aggregation moved into SQL.

Expected numbers were computed with the previous Python loop over every snapshot row.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.platform.db import AsyncSessionLocal
from src.readmodel.backtesting_service import BacktestingService
from src.thesis.models import Thesis, ThesisReview, ThesisSnapshot

U = "u-d18"
T0 = datetime(2026, 10, 1, 3, 0, tzinfo=UTC)

# thesis -> (verdict history oldest→newest, snapshot pnl_pct values)
FIXTURE = {
    "HPG": (["BEARISH", "BULLISH"], [2.0, -1.0, 4.5, None]),
    "FPT": (["BEARISH"], [-3.0, 1.0, -0.5]),
    "VNM": (["NEUTRAL"], [4.0, 6.0, -4.99]),
    "MWG": (["WATCHLIST"], [0.0, -2.0]),
    "SSI": (["BULLISH"], []),
}


@pytest.mark.anyio
async def test_verdict_accuracy_pinned() -> None:
    async with AsyncSessionLocal() as s:
        for ticker, (verdicts, pnls) in FIXTURE.items():
            t = Thesis(user_id=U, ticker=ticker, title=ticker)
            s.add(t)
            await s.flush()
            for i, v in enumerate(verdicts):
                s.add(
                    ThesisReview(
                        thesis_id=t.id,
                        verdict=v,
                        confidence=0.5,
                        reasoning="x",
                        reviewed_at=T0 + timedelta(days=i),
                    )
                )
            for i, p in enumerate(pnls):
                s.add(
                    ThesisSnapshot(thesis_id=t.id, pnl_pct=p, snapshotted_at=T0 + timedelta(days=i))
                )
        await s.commit()
        out = await BacktestingService(s).get_verdict_accuracy(U)
    assert out == [
        {"verdict": "BEARISH", "total": 3, "avg_pnl": -0.83, "accuracy_pct": 66.67},
        {"verdict": "BULLISH", "total": 3, "avg_pnl": 1.83, "accuracy_pct": 66.67},
        {"verdict": "NEUTRAL", "total": 3, "avg_pnl": 1.67, "accuracy_pct": 66.67},
        {"verdict": "WATCHLIST", "total": 2, "avg_pnl": -1.0, "accuracy_pct": 50.0},
    ]
