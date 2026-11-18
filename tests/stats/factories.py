"""Synthetic data builders for tests/stats (deterministic, seeded)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

from src.stats import FundamentalSnapshot, PitFundamentals, PriceFrame


def frame_from_closes(
    closes: Sequence[float],
    *,
    ticker: str = "AAA",
    start: str = "2020-01-01",
    volumes: Sequence[float] | None = None,
    opens: Sequence[float] | None = None,
    adjusted: bool = True,
    index: pd.DatetimeIndex | None = None,
) -> PriceFrame:
    idx = index if index is not None else pd.bdate_range(start, periods=len(closes), name="date")
    c = np.asarray(closes, dtype=float)
    o = np.asarray(opens, dtype=float) if opens is not None else c
    v = np.asarray(volumes, dtype=float) if volumes is not None else np.full(len(c), 1000.0)
    df = pd.DataFrame(
        {"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c, "volume": v},
        index=idx,
    )
    return PriceFrame(ticker, df, source="test", adjusted=adjusted)


def random_frame(
    n: int = 800, *, seed: int = 0, ticker: str = "AAA", start: str = "2018-01-01"
) -> PriceFrame:
    rng = np.random.default_rng(seed)
    closes = 20_000 * np.exp(np.cumsum(rng.normal(0.0002, 0.02, n)))
    volumes = rng.integers(50_000, 500_000, n).astype(float)
    return frame_from_closes(closes, ticker=ticker, start=start, volumes=volumes)


def quarterly_pe(
    seed: int = 0, quarters: int = 24, start: date = date(2017, 3, 31)
) -> PitFundamentals:
    """Quarterly P/E published 45 days after each quarter end."""
    rng = np.random.default_rng(seed)
    ends = pd.date_range(start, periods=quarters, freq="QE")
    snaps = [
        FundamentalSnapshot(
            period_end=e.date(),
            published_on=(e + pd.Timedelta(days=45)).date(),
            values={"pe": float(rng.uniform(6, 25)), "pb": float(rng.uniform(0.8, 4))},
        )
        for e in ends
    ]
    return PitFundamentals(snaps)
