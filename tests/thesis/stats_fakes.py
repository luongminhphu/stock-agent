"""A real market.StatsService over synthetic candles (no network) for thesis tests."""

from __future__ import annotations

from datetime import date

import pandas as pd

from src.market.ohlcv_service import Candle
from src.market.registry_types import Exchange, Sector, SymbolInfo
from src.market.stats_service import MARKET_SYMBOL, StatsService
from src.stats.frame import PriceFrame
from tests.stats.factories import random_frame

TODAY = date(2026, 6, 30)


def _frame(ticker: str, start: str, seed: int) -> PriceFrame:
    n = len(pd.bdate_range(start, TODAY))
    return random_frame(n, seed=seed, ticker=ticker, start=start)


def _candles(frame: PriceFrame) -> list[Candle]:
    return [
        Candle(
            ticker=frame.ticker,
            date=ts.date(),
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=int(r.volume),
            value=0.0,
        )
        for ts, r in frame.data.iterrows()
    ]


class FakeCandles:
    def __init__(self, frames: dict[str, PriceFrame]) -> None:
        self.bars = {t: _candles(f) for t, f in frames.items()}

    async def get_candles(self, ticker: str, from_date: date, to_date: date) -> list[Candle]:
        return [c for c in self.bars.get(ticker, []) if from_date <= c.date <= to_date]


class FakeRegistry:
    def __init__(self, tickers: list[str]) -> None:
        self._by = {t: SymbolInfo(t, t, Exchange.HOSE, Sector.TECHNOLOGY) for t in tickers}

    def get(self, ticker: str) -> SymbolInfo | None:
        return self._by.get(ticker.upper())

    def list_by_sector(self, sector: Sector) -> list[SymbolInfo]:
        return [i for i in self._by.values() if i.sector == sector]


def stats_service() -> StatsService:
    frames = {
        "FPT": _frame("FPT", "2016-01-04", 11),
        MARKET_SYMBOL: _frame(MARKET_SYMBOL, "2010-01-04", 12),
    }
    return StatsService(
        FakeCandles(frames),
        registry=FakeRegistry(["FPT"]),
        today=lambda: TODAY,
        session_closed=lambda _t: True,
    )
