"""Month-of-year and day-of-week return statistics with multiple-testing control.

- Monthly return = last close of a calendar month / last close of the previous month - 1. The
  month of the last session is dropped (it may be incomplete), as is the first month (no
  previous month-end).
- Daily return = close-to-close; grouped by weekday (Monday..Friday).
- Test: two-sided one-sample Student t-test of mean = 0 per bucket (``scipy.stats.ttest_1samp``).
  We test the *mean* because the question is "is the average return of this month different
  from zero"; Wilcoxon tests a median/symmetry hypothesis instead. Buckets with fewer than 3
  values get no p-value.
- Benjamini–Hochberg adjustment at ``alpha`` (default 5%), separately for the 12 months and for
  the 5 weekdays (two families). Only buckets whose adjusted p-value is <= alpha are reported as
  "different from zero"; the summary says so explicitly when none survives.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict
from scipy import stats as sps

from src.stats import _format as fmt
from src.stats.common import Period, Quantiles, small_sample_note, summary, truncate
from src.stats.frame import PriceFrame
from src.stats.report import SMALL_SAMPLE

DEFAULT_ALPHA = 0.05
MIN_TEST_N = 3
WEEKDAYS_VI = ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu")


class SeasonBucket(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["month", "weekday"]
    key: int
    label: str
    n: int
    hits: int
    mean: float | None
    quantiles: Quantiles
    p_value: float | None
    p_adjusted: float | None
    significant: bool

    @property
    def small_sample(self) -> bool:
        return self.n < SMALL_SAMPLE

    def detail_line(self) -> str:
        if self.n == 0 or self.mean is None:
            return f"{self.label}: chưa có dữ liệu."
        p = (
            "chưa đủ mẫu để kiểm định"
            if self.p_value is None
            else (f"p = {self.p_value:.3f}, p sau BH = {self.p_adjusted:.3f}".replace(".", ","))
        )
        verdict = "khác 0 sau hiệu chỉnh" if self.significant else "không khác 0 sau hiệu chỉnh"
        return (
            f"{self.label}: {self.hits}/{self.n} lần cao hơn, trung bình {fmt.pct(self.mean)}, "
            f"{self.quantiles.text()}; {p} ({verdict})."
        )


class SeasonalityReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    period: Period
    alpha: float
    test: str = "t-test một mẫu (trung bình = 0), hiệu chỉnh Benjamini–Hochberg"
    months: list[SeasonBucket]
    weekdays: list[SeasonBucket]

    @property
    def survivors(self) -> list[SeasonBucket]:
        return [b for b in (*self.months, *self.weekdays) if b.significant]

    def plain_summary(self) -> str:
        alpha = fmt.pct(self.alpha, 0, signed=False)
        survivors = self.survivors
        n_years = min((b.n for b in self.months if b.n), default=0)
        if not survivors:
            first = (
                f"{self.period.text().capitalize()}, không tháng nào và không thứ nào trong tuần "
                f"của {self.ticker} có lợi nhuận trung bình khác 0 sau khi hiệu chỉnh kiểm định "
                f"nhiều lần (Benjamini–Hochberg, mức {alpha})."
            )
        else:
            parts = [
                f"{b.label} ({b.hits}/{b.n} lần cao hơn, trung bình {fmt.pct(b.mean or 0.0)})"
                for b in sorted(survivors, key=lambda b: b.p_adjusted or 0.0)[:3]
            ]
            if len(survivors) > 3:
                parts.append(f"{len(survivors) - 3} mục khác")
            first = (
                f"{self.period.text().capitalize()}, sau hiệu chỉnh Benjamini–Hochberg (mức "
                f"{alpha}) chỉ còn {', '.join(parts)} của {self.ticker} có lợi nhuận trung bình khác 0."
            )
        n_days = min((b.n for b in self.weekdays if b.n), default=0)
        note = small_sample_note(n_years, "lần quan sát mỗi tháng")
        second = (
            f"Mỗi tháng có ít nhất {n_years} lần quan sát, mỗi thứ trong tuần ít nhất "
            f"{fmt.count(n_days)} phiên"
        )
        second += f"; {note}." if note else "."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        return [b.detail_line() for b in (*self.months, *self.weekdays)]

    def warnings(self) -> list[str]:
        if any(b.small_sample for b in self.months):
            return [f"Mỗi tháng có dưới {SMALL_SAMPLE} lần quan sát, kết quả kém tin cậy."]
        return []


def benjamini_hochberg(p_values: Sequence[float]) -> np.ndarray:
    """BH adjusted p-values (step-up, monotone, capped at 1), same order as the input."""
    p = np.asarray(p_values, dtype=float)
    m = p.size
    if m == 0:
        return p
    order = np.argsort(p)
    scaled = p[order] * m / np.arange(1, m + 1)
    adjusted = np.minimum.accumulate(scaled[::-1])[::-1]
    out = np.empty(m)
    out[order] = np.minimum(adjusted, 1.0)
    return out


def monthly_returns(close: pd.Series) -> pd.Series:
    """Complete calendar-month returns indexed by month end."""
    if close.empty:
        return close.copy()
    month_end = close.groupby(close.index.to_period("M")).last()
    month_end = month_end.iloc[:-1]  # the last month may be incomplete
    return month_end.pct_change().dropna()


def _buckets(
    returns: pd.Series,
    keys: pd.Index,
    kind: Literal["month", "weekday"],
    labels: dict[int, str],
    alpha: float,
) -> list[SeasonBucket]:
    groups = {k: returns.to_numpy()[keys.to_numpy() == k] for k in labels}
    raw_p: dict[int, float] = {}
    for k, arr in groups.items():
        if arr.size >= MIN_TEST_N and np.std(arr) > 0:
            raw_p[k] = float(sps.ttest_1samp(arr, 0.0).pvalue)
    adj = dict(zip(raw_p, benjamini_hochberg(list(raw_p.values())), strict=True))
    out = []
    for k, arr in groups.items():
        out.append(
            SeasonBucket(
                kind=kind,
                key=k,
                label=labels[k],
                n=int(arr.size),
                hits=int(np.count_nonzero(arr > 0)),
                mean=float(arr.mean()) if arr.size else None,
                quantiles=Quantiles.of(arr),
                p_value=raw_p.get(k),
                p_adjusted=float(adj[k]) if k in adj else None,
                significant=k in adj and adj[k] <= alpha,
            )
        )
    return out


def analyze_seasonality(
    frame: PriceFrame, *, as_of: date | None = None, alpha: float = DEFAULT_ALPHA
) -> SeasonalityReport:
    """Month-of-year and weekday statistics from sessions dated <= ``as_of``."""
    f = truncate(frame, as_of)
    period = Period.of(f.data.index)
    if period is None:
        raise ValueError(f"no price data for {frame.ticker}")
    monthly = monthly_returns(f.close)
    daily = f.close.pct_change().dropna()
    months = _buckets(
        monthly,
        pd.Index(monthly.index.month),
        "month",
        {m: f"tháng {m}" for m in range(1, 13)},
        alpha,
    )
    weekdays = _buckets(
        daily,
        pd.Index(daily.index.weekday),
        "weekday",
        dict(enumerate(WEEKDAYS_VI)),
        alpha,
    )
    return SeasonalityReport(
        ticker=f.ticker, period=period, alpha=alpha, months=months, weekdays=weekdays
    )
