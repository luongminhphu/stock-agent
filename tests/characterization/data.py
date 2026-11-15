"""Deterministic synthetic market data for characterization tests."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Candle:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


def business_days(start: date, n: int) -> list[date]:
    out: list[date] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def make_bars(seed: int, n: int = 2600, start_price: float = 20_000.0) -> list[Candle]:
    """Regime-switching random walk on the HOSE tick grid (prices in VND)."""
    rng = random.Random(seed)
    days = business_days(date(2015, 1, 5), n)
    bars: list[Candle] = []
    price = start_price
    drift = 0.0
    for i, d in enumerate(days):
        if i % 120 == 0:  # new regime every ~6 months
            drift = rng.choice([-0.0015, -0.0005, 0.0, 0.0008, 0.0018])
        ret = drift + rng.gauss(0, 0.018)
        open_ = price
        close = max(1_000.0, round(price * (1 + ret), -1))
        high = round(max(open_, close) * (1 + abs(rng.gauss(0, 0.006))), -1)
        low = round(min(open_, close) * (1 - abs(rng.gauss(0, 0.006))), -1)
        vol = int(1_000_000 * (1 + abs(rng.gauss(0, 0.6))) * (1.8 if i % 97 < 5 else 1.0))
        bars.append(Candle(d, open_, high, low, close, vol))
        price = close
    return bars
