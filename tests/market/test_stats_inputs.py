"""market -> stats loaders: candles to PriceFrame, cross-check with stored events, PIT."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from src.market.baserate import FundamentalPoint
from src.market.corporate_actions import MANUAL_SOURCE, CorporateActionRepository
from src.market.models import DailyCandle
from src.market.stats_inputs import (
    check_price_adjustment,
    load_price_frame,
    load_price_frames,
    pit_from_points,
)
from src.stats import PriceVsMA, conditional_returns
from src.stats.adjust import CorporateAction, CorporateActionKind


def _candles(ticker: str, closes: list[float], start: date = date(2024, 6, 3)) -> list[DailyCandle]:
    days = pd.bdate_range(start, periods=len(closes))
    return [
        DailyCandle(ticker=ticker, date=d.date(), open=c, high=c, low=c, close=c, volume=1000)
        for d, c in zip(days, closes, strict=True)
    ]


async def test_load_price_frames_one_query_for_basket(session):
    session.add_all(_candles("AAA", [10, 11, 12]) + _candles("BBB", [20, 21]))
    await session.commit()
    frames = await load_price_frames(session, ["aaa", "BBB", "CCC"])
    assert set(frames) == {"AAA", "BBB"}
    aaa = frames["AAA"]
    assert aaa.close.tolist() == [10, 11, 12]
    assert aaa.adjusted is True and aaa.source == "vci" and aaa.delisted_on is None
    assert aaa.start == date(2024, 6, 3) and aaa.end == date(2024, 6, 5)
    window = await load_price_frame(session, "AAA", start=date(2024, 6, 4), end=date(2024, 6, 4))
    assert window is not None and window.close.tolist() == [11]
    assert await load_price_frame(session, "ZZZ") is None
    assert await load_price_frames(session, []) == {}


async def test_loaded_frame_feeds_the_engine(session):
    closes = [10_000 + (i % 7) * 100 + i for i in range(120)]
    session.add_all(_candles("AAA", closes, start=date(2024, 1, 1)))
    await session.commit()
    frames = await load_price_frames(session, ["AAA"])
    result = conditional_returns(
        "AAA", PriceVsMA(window=10, side="above"), frames=frames, horizons=(5,)
    )
    assert result.horizon(5).baseline.n == 120 - 9 - 5


async def test_check_price_adjustment_flags_unadjusted_stored_series(session):
    # Stored series still shows the mechanical 20% stock-dividend drop on 2024-06-05.
    session.add_all(_candles("AAA", [36000, 36000, 30000, 30100]))
    await CorporateActionRepository(session).add_if_absent(
        "AAA",
        [
            CorporateAction(
                ex_date=date(2024, 6, 5), kind=CorporateActionKind.STOCK_DIVIDEND, ratio=0.2
            )
        ],
        source=MANUAL_SOURCE,
    )
    await session.commit()
    warnings = await check_price_adjustment(session, "AAA")
    assert [w.code for w in warnings] == ["unadjusted_jump"]


async def test_check_price_adjustment_passes_adjusted_series(session):
    session.add_all(_candles("AAA", [30000, 30000, 30000, 30100]))
    await CorporateActionRepository(session).add_if_absent(
        "AAA",
        [
            CorporateAction(
                ex_date=date(2024, 6, 5), kind=CorporateActionKind.STOCK_DIVIDEND, ratio=0.2
            )
        ],
        source=MANUAL_SOURCE,
    )
    await session.commit()
    assert await check_price_adjustment(session, "AAA") == []
    assert await check_price_adjustment(session, "NONE") == []


def test_pit_from_points_keeps_publication_dates():
    q_end = date(2024, 3, 31)
    pit = pit_from_points(
        [
            FundamentalPoint(published_on=q_end + timedelta(days=45), pe=12.5, eps_growth_yoy=0.1),
            FundamentalPoint(published_on=date(2024, 8, 14), pe=None, eps_growth_yoy=0.2),
        ]
    )
    assert pit.value_as_of("pe", date(2024, 5, 14)) is None
    assert pit.value_as_of("pe", date(2024, 5, 15)) == 12.5
    assert pit.value_as_of("eps_growth_yoy", date(2024, 9, 1)) == 0.2
    assert pit.value_as_of("pe", date(2024, 9, 1)) is None  # newest snapshot has no P/E
