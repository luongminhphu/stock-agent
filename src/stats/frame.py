"""PriceFrame: one ticker's daily OHLCV history plus the metadata the engine needs.

The frame is immutable by convention: every transformation (adjustment, truncation) returns a
new frame. Rows are trading sessions, so "h sessions later" is simply ``h`` rows later.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close")
COLUMNS: tuple[str, ...] = (*PRICE_COLUMNS, "volume")


@dataclass(frozen=True)
class PriceFrame:
    """Daily bars of one ticker, indexed by session date (``DatetimeIndex``, ascending, unique).

    ``source`` names the data source, ``adjusted`` says whether prices are already adjusted for
    corporate actions, ``delisted_on`` is set for delisted tickers (step 1 loads none, the field
    exists so adding them later does not change the API).
    """

    ticker: str
    data: pd.DataFrame
    source: str = "unknown"
    adjusted: bool = True
    delisted_on: date | None = None

    def __post_init__(self) -> None:
        missing = [c for c in COLUMNS if c not in self.data.columns]
        if missing:
            raise ValueError(f"PriceFrame {self.ticker}: missing columns {missing}")
        if not isinstance(self.data.index, pd.DatetimeIndex):
            raise ValueError(f"PriceFrame {self.ticker}: index must be a DatetimeIndex")
        if not self.data.index.is_monotonic_increasing or not self.data.index.is_unique:
            raise ValueError(f"PriceFrame {self.ticker}: index must be ascending and unique")
        closes = self.data["close"].to_numpy(dtype=float)
        if len(closes) and (not np.all(np.isfinite(closes)) or np.any(closes <= 0)):
            raise ValueError(f"PriceFrame {self.ticker}: close prices must be finite and > 0")

    @classmethod
    def from_records(
        cls,
        ticker: str,
        records: Iterable[Mapping[str, Any]],
        *,
        source: str = "unknown",
        adjusted: bool = True,
        delisted_on: date | None = None,
    ) -> PriceFrame:
        """Build from rows with keys ``date, open, high, low, close, volume`` (any order)."""
        rows = list(records)
        if rows:
            df = pd.DataFrame(rows)
            df["date"] = pd.to_datetime(df["date"])
            df = df.drop_duplicates("date", keep="last").sort_values("date").set_index("date")
        else:
            df = pd.DataFrame(columns=list(COLUMNS), index=pd.DatetimeIndex([], name="date"))
        df = df.reindex(columns=list(COLUMNS)).astype(float)
        df.index.name = "date"
        return cls(ticker, df, source=source, adjusted=adjusted, delisted_on=delisted_on)

    def __len__(self) -> int:
        return len(self.data)

    @property
    def close(self) -> pd.Series:
        return self.data["close"]

    @property
    def volume(self) -> pd.Series:
        return self.data["volume"]

    @property
    def start(self) -> date | None:
        return self.data.index[0].date() if len(self.data) else None

    @property
    def end(self) -> date | None:
        return self.data.index[-1].date() if len(self.data) else None

    def with_data(self, data: pd.DataFrame, **changes: Any) -> PriceFrame:
        return replace(self, data=data, **changes)

    def until(self, last: date) -> PriceFrame:
        """Rows dated on or before ``last`` (used by look-ahead tests and as-of views)."""
        return self.with_data(self.data.loc[: pd.Timestamp(last)].copy())
