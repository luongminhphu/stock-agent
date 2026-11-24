"""How hot the last ``window`` sessions are versus the ticker's own history, and chase buys.

- Window return(t) = close(t) / close(t - window) - 1. History for a date d uses only window
  returns ending on sessions <= d (expanding, point in time; the latest value is included, as in
  ``stats.extremes``).
- "Hot" = the latest window return is >= P``hot_pct`` of that history (``numpy.percentile``).
- A "chase buy" is a buy dated d whose first session >= d is hot by that same rule. Its outcome is
  the return from that session's close to the close ``horizon`` sessions later (or the last
  close if the data ends first, flagged ``complete=False``).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import (
    Period,
    Unavailable,
    percentile_rank,
    small_sample_warning,
    summary,
    truncate,
)
from src.stats.frame import PriceFrame
from src.stats.report import PERCENTILE_METHOD, SMALL_SAMPLE

HOT_WINDOW = 20
HOT_PCT = 90.0
CHASE_HORIZON = 60


class MomentumReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    period: Period
    window: int
    current_return: float
    current_percentile: float
    is_hot: bool
    n_history: int

    def plain_summary(self) -> str:
        return summary(
            f"Giá {self.ticker} {fmt.horizon_label(self.window)} qua {fmt.pct(self.current_return)}, "
            f"nằm ở percentile {fmt.pct(self.current_percentile, 0, signed=False)} so với "
            f"{fmt.count(self.n_history)} lần cùng kỳ {self.period.text()}."
        )

    def detail_lines(self) -> list[str]:
        state = "thuộc nhóm tăng nóng" if self.is_hot else "chưa thuộc nhóm tăng nóng"
        return [
            f"Lợi nhuận {self.window} phiên gần nhất: {fmt.pct(self.current_return)}, "
            f"percentile {fmt.pct(self.current_percentile, 0, signed=False)} trên "
            f"{fmt.count(self.n_history)} giá trị; {state}."
        ]

    def warnings(self) -> list[str]:
        return small_sample_warning(self.n_history, "giá trị lịch sử")


class ChaseOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    buy_date: date
    ret: float
    sessions: int
    complete: bool


def _hot(hist: np.ndarray, hot_pct: float) -> bool:
    return len(hist) >= SMALL_SAMPLE and hist[-1] >= np.percentile(
        hist, hot_pct, method=PERCENTILE_METHOD
    )


def analyze_momentum(
    frame: PriceFrame,
    *,
    as_of: date | None = None,
    window: int = HOT_WINDOW,
    hot_pct: float = HOT_PCT,
) -> MomentumReport | Unavailable:
    f = truncate(frame, as_of)
    hist = f.close.pct_change(window).dropna().to_numpy(dtype=float)
    if len(hist) < SMALL_SAMPLE:
        return Unavailable(
            reason=f"Chưa đủ lịch sử: cần ít nhất {SMALL_SAMPLE} lợi nhuận {window} phiên, "
            f"hiện có {len(hist)}."
        )
    period = Period.of(f.data.index)
    assert period is not None
    return MomentumReport(
        ticker=f.ticker,
        period=period,
        window=window,
        current_return=float(hist[-1]),
        current_percentile=percentile_rank(hist, float(hist[-1])) or 0.0,
        is_hot=bool(_hot(hist, hot_pct)),
        n_history=len(hist),
    )


def chase_outcomes(
    frame: PriceFrame,
    buy_dates: Sequence[date],
    *,
    window: int = HOT_WINDOW,
    hot_pct: float = HOT_PCT,
    horizon: int = CHASE_HORIZON,
) -> list[ChaseOutcome]:
    """Outcomes of the buys that were chase buys; other buys and dates outside the data are dropped."""
    idx = frame.data.index
    close = frame.close.to_numpy(dtype=float)
    rets = frame.close.pct_change(window).to_numpy(dtype=float)
    out: list[ChaseOutcome] = []
    for d in buy_dates:
        ts = pd.Timestamp(d)
        if len(idx) == 0 or ts < idx[0]:
            continue
        pos = int(idx.searchsorted(ts, side="left"))
        if pos >= len(idx) - 1:  # no session after the buy: nothing to measure
            continue
        hist = rets[: pos + 1]
        if not _hot(hist[~np.isnan(hist)], hot_pct) or np.isnan(rets[pos]):
            continue
        end = min(pos + horizon, len(idx) - 1)
        out.append(
            ChaseOutcome(
                ticker=frame.ticker,
                buy_date=d,
                ret=float(close[end] / close[pos] - 1.0),
                sessions=end - pos,
                complete=end - pos == horizon,
            )
        )
    return out
