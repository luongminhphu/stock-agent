"""Building blocks shared by the step-2 analyses (drawdown, volregime, liquidity, ...).

Every analysis result follows the same two layers as ``report.ConditionalReturns``:
``plain_summary()`` (at most two plain Vietnamese sentences, frequency first, always with n and
the data period, checked by ``language.check_plain_language``) and ``detail_lines()`` plus the
typed numeric fields. Missing inputs never become made-up numbers: they become ``Unavailable``
with a Vietnamese reason.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.episodes import baseline_returns, episode_returns, forward_returns
from src.stats.frame import PriceFrame
from src.stats.language import check_plain_language, count_sentences
from src.stats.report import PERCENTILE_METHOD, SMALL_SAMPLE, HorizonStats

MAX_SUMMARY_SENTENCES = 2


class Unavailable(BaseModel):
    """A part of a result that cannot be computed from the data given (reason in Vietnamese)."""

    model_config = ConfigDict(frozen=True)

    available: Literal[False] = False
    reason: str


class Period(BaseModel):
    """First and last date of the data a statistic was computed from."""

    model_config = ConfigDict(frozen=True)

    start: date
    end: date

    @classmethod
    def of(cls, index: pd.Index) -> Period | None:
        if len(index) == 0:
            return None
        return cls(start=pd.Timestamp(index[0]).date(), end=pd.Timestamp(index[-1]).date())

    def text(self) -> str:
        """``"từ 01/2010 đến 11/2026"``."""
        return f"từ {fmt.month(self.start)} đến {fmt.month(self.end)}"


class Quantiles(BaseModel):
    """n and P10/P50/P90 of a sample (``None`` when it is empty)."""

    model_config = ConfigDict(frozen=True)

    n: int
    p10: float | None
    p50: float | None
    p90: float | None

    @classmethod
    def of(cls, values: Sequence[float] | np.ndarray) -> Quantiles:
        arr = np.asarray(values, dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size == 0:
            return cls(n=0, p10=None, p50=None, p90=None)
        p10, p50, p90 = np.percentile(arr, [10, 50, 90], method=PERCENTILE_METHOD)
        return cls(n=int(arr.size), p10=float(p10), p50=float(p50), p90=float(p90))

    @property
    def small_sample(self) -> bool:
        return self.n < SMALL_SAMPLE

    def text(self, render: Literal["pct", "number"] = "pct") -> str:
        if self.p10 is None or self.p50 is None or self.p90 is None:
            return "chưa có số liệu"
        f = fmt.pct if render == "pct" else number
        return f"P10 {f(self.p10)}, P50 {f(self.p50)}, P90 {f(self.p90)}"


def percentile_rank(history: Sequence[float] | np.ndarray, value: float) -> float | None:
    """Share of ``history`` that is <= ``value`` (0..1), the same rank as ``pit``; None if empty."""
    arr = np.asarray(history, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0 or not np.isfinite(value):
        return None
    return float(np.mean(arr <= value))


def summary(*sentences: str) -> str:
    """Join sentences, enforce the two-sentence limit and the plain-language guard."""
    text = " ".join(s.strip() for s in sentences if s.strip())
    if count_sentences(text) > MAX_SUMMARY_SENTENCES:
        raise ValueError(f"summary has more than {MAX_SUMMARY_SENTENCES} sentences: {text}")
    return check_plain_language(text)


def small_sample_note(n: int, unit: str = "lần") -> str:
    """Clause appended when 0 < n < 30 (empty otherwise: nothing to qualify at n = 0)."""
    if n >= SMALL_SAMPLE or n == 0:
        return ""
    return f"chỉ có {fmt.count(n)} {unit} nên kết quả kém tin cậy"


def small_sample_warning(n: int, unit: str = "lần") -> list[str]:
    if n >= SMALL_SAMPLE:
        return []
    return [f"Chỉ có {fmt.count(n)} {unit}, dưới {SMALL_SAMPLE} nên kết quả kém tin cậy."]


def number(x: float, digits: int = 2) -> str:
    """Plain decimal with a comma and the typographic minus: ``-0.5 -> "−0,50"``."""
    body = f"{abs(x):.{digits}f}".replace(".", ",")
    return f"{fmt.MINUS}{body}" if x < 0 and round(abs(x), digits) != 0 else body


def money(vnd: float) -> str:
    """VND amount in words a retail user reads: ``1.2e9 -> "1,2 tỷ đồng"``."""
    sign = fmt.MINUS if vnd < 0 else ""
    v = abs(vnd)
    if v >= 1e9:
        return f"{sign}{number(v / 1e9, 1)} tỷ đồng"
    if v >= 1e6:
        return f"{sign}{number(v / 1e6, 1)} triệu đồng"
    return f"{sign}{fmt.count(round(v))} đồng"


def truncate(frame: PriceFrame, as_of: date | None) -> PriceFrame:
    """The frame as it was known at the close of ``as_of`` (whole frame when None)."""
    return frame if as_of is None else frame.until(as_of)


def horizon_stats(
    frame: PriceFrame, signal: pd.Series, defined: pd.Series, horizon: int
) -> HorizonStats:
    """Independent episodes of ``signal`` vs the baseline of every defined day (one ticker).

    Same rules as ``returns.conditional_returns``: episodes do not overlap, outcomes must be
    known, the baseline uses every day where the signal is defined.
    """
    close = frame.close
    returns, _, n_days = episode_returns(close, (signal & defined).astype(bool), horizon)
    base = baseline_returns(close, horizon, defined)
    known = np.isfinite(forward_returns(close, horizon).to_numpy()) & defined.to_numpy(bool)
    positions = np.flatnonzero(known)
    period: tuple[date | None, date | None] = (None, None)
    if len(positions):
        index = frame.data.index
        period = (index[positions[0]].date(), index[positions[-1] + horizon].date())
    return HorizonStats.build(horizon, returns, n_days, base, period)
