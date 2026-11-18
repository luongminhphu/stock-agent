"""Point-in-time fundamentals: a value is visible on day t only if it was published on or
before t. Nothing here ever looks at ``period_end`` to decide visibility.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict


class FundamentalSnapshot(BaseModel):
    """Fundamentals of one reporting period, known from ``published_on``."""

    model_config = ConfigDict(frozen=True)

    published_on: date
    period_end: date | None = None
    values: dict[str, float]


class PitFundamentals:
    """Snapshots of one ticker sorted by publication date.

    When two snapshots share a publication date the later one in the input wins.
    """

    def __init__(self, snapshots: Iterable[FundamentalSnapshot]) -> None:
        by_day: dict[date, FundamentalSnapshot] = {}
        for snap in snapshots:
            by_day[snap.published_on] = snap
        self._snaps = [by_day[d] for d in sorted(by_day)]
        self._published = pd.DatetimeIndex([pd.Timestamp(s.published_on) for s in self._snaps])

    def __len__(self) -> int:
        return len(self._snaps)

    @property
    def snapshots(self) -> list[FundamentalSnapshot]:
        return list(self._snaps)

    def as_of(self, day: date) -> FundamentalSnapshot | None:
        """Latest snapshot published on or before ``day``."""
        pos = int(self._published.searchsorted(pd.Timestamp(day), side="right")) - 1
        return self._snaps[pos] if pos >= 0 else None

    def value_as_of(self, name: str, day: date) -> float | None:
        snap = self.as_of(day)
        return None if snap is None else snap.values.get(name)

    def history(self, name: str, until: date) -> list[float]:
        """All published values of ``name`` up to ``until``, oldest first."""
        cutoff = pd.Timestamp(until)
        return [
            s.values[name]
            for s, p in zip(self._snaps, self._published, strict=True)
            if p <= cutoff and name in s.values
        ]

    def series(self, name: str, index: pd.DatetimeIndex) -> pd.Series:
        """Value visible on each date of ``index`` (NaN before the first publication)."""
        raw = np.array([s.values.get(name, np.nan) for s in self._snaps], dtype=float)
        return self._spread(raw, index)

    def percentile_rank_series(
        self, name: str, index: pd.DatetimeIndex, *, lookback: int, min_history: int
    ) -> pd.Series:
        """Rank (0..1) of the visible value among the last ``lookback`` published values.

        Rank = share of those values that are <= the current one. The rank of a snapshot uses
        only snapshots published up to it, so the value on day t uses only data known at t.
        NaN while fewer than ``min_history`` values are available.
        """
        ranks: list[float] = []
        hist: list[float] = []
        for snap in self._snaps:
            v = snap.values.get(name)
            if v is None or not np.isfinite(v):
                ranks.append(np.nan)
                continue
            hist.append(v)
            window = np.asarray(hist[-lookback:], dtype=float)
            ranks.append(float(np.mean(window <= v)) if len(window) >= min_history else np.nan)
        return self._spread(np.asarray(ranks, dtype=float), index)

    def _spread(self, per_snapshot: np.ndarray, index: pd.DatetimeIndex) -> pd.Series:
        """Map one value per snapshot onto ``index`` (as-of join on publication date)."""
        if len(per_snapshot) == 0:
            return pd.Series(np.nan, index=index, dtype=float)
        pos = self._published.searchsorted(index, side="right") - 1
        out = np.where(pos >= 0, per_snapshot[np.clip(pos, 0, None)], np.nan)
        return pd.Series(out, index=index, dtype=float)
