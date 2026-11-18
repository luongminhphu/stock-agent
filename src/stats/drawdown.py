"""Drawdown from the running high, how unusual today's drawdown is, and past recoveries.

Definitions (closes, adjusted prices):

- drawdown(t) = close(t) / max(close(0..t)) - 1 (<= 0). The running high uses only data <= t.
- Current percentile = share of all sessions up to ``as_of`` whose drawdown was <= today's,
  i.e. "as deep or deeper". A small value means today's drawdown is rare.
- A drawdown episode starts at a running high (peak), ends at the first later close >= the
  peak close (recovery). The trough is the lowest close in between. Only episodes at least
  ``min_depth`` deep are kept. ``recovery_sessions`` counts sessions from the trough to the
  recovery; episodes still under water at ``as_of`` are counted separately (unrecovered), so
  the distribution is never biased by pretending they recovered.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import (
    Period,
    Quantiles,
    percentile_rank,
    small_sample_note,
    small_sample_warning,
    summary,
    truncate,
)
from src.stats.frame import PriceFrame

DEFAULT_MIN_DEPTH = 0.10


class DrawdownEpisode(BaseModel):
    model_config = ConfigDict(frozen=True)

    peak_date: date
    trough_date: date
    recovery_date: date | None
    depth: float
    sessions_to_trough: int
    recovery_sessions: int | None

    @property
    def recovered(self) -> bool:
        return self.recovery_date is not None


class DrawdownReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    period: Period
    n_sessions: int
    current_drawdown: float
    running_high: float
    running_high_date: date
    current_percentile: float
    n_as_deep: int
    min_depth: float
    episodes: list[DrawdownEpisode]
    n_recovered: int
    n_unrecovered: int
    recovery_sessions: Quantiles
    depth: Quantiles

    @property
    def as_of(self) -> date:
        return self.period.end

    def plain_summary(self) -> str:
        first = (
            f"Ngày {fmt.day(self.as_of)}, giá {self.ticker} thấp hơn "
            f"{fmt.pct(-self.current_drawdown, signed=False)} so với đỉnh ngày "
            f"{fmt.day(self.running_high_date)}; {self.period.text()} có "
            f"{fmt.count(self.n_as_deep)}/{fmt.count(self.n_sessions)} phiên giảm sâu bằng hoặc "
            f"hơn mức này ({fmt.pct(self.current_percentile, 0, signed=False)})."
        )
        if self.current_drawdown == 0:
            first = f"Ngày {fmt.day(self.as_of)}, giá {self.ticker} đang ở mức cao nhất {self.period.text()}."
        depth = fmt.pct(self.min_depth, 0, signed=False)
        rec = self.recovery_sessions
        if self.n_recovered == 0 or rec.p50 is None:
            second = f"Chưa có đợt giảm từ {depth} trở lên nào đã về lại đỉnh cũ"
        else:
            second = (
                f"Trong {self.n_recovered} đợt giảm từ {depth} trở lên đã về lại đỉnh cũ, mức "
                f"giữa là {fmt.count(round(rec.p50))} phiên tính từ đáy"
            )
        if self.n_unrecovered:
            second += f" ({self.n_unrecovered} đợt chưa về lại đỉnh)"
        note = small_sample_note(self.n_recovered, "đợt")
        second += f"; {note}." if note else "."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = [
            f"Drawdown hiện tại: {fmt.pct(self.current_drawdown)} so với đỉnh "
            f"{fmt.day(self.running_high_date)}; percentile {fmt.pct(self.current_percentile, 0, signed=False)} "
            f"trên {fmt.count(self.n_sessions)} phiên {self.period.text()}.",
            f"Đợt giảm từ {fmt.pct(self.min_depth, 0, signed=False)}: {len(self.episodes)} đợt, "
            f"{self.n_recovered} đã về lại đỉnh, {self.n_unrecovered} chưa; độ sâu {self.depth.text()}.",
            f"Số phiên từ đáy về lại đỉnh (n = {self.recovery_sessions.n}): "
            f"{self.recovery_sessions.text('number')}.",
        ]
        return lines

    def warnings(self) -> list[str]:
        return small_sample_warning(self.n_recovered, "đợt đã về lại đỉnh")


def drawdown_series(close: pd.Series) -> pd.Series:
    """``close / running max - 1``; causal (value at t uses closes <= t)."""
    return close / close.cummax() - 1.0


def drawdown_episodes(
    close: pd.Series, min_depth: float = DEFAULT_MIN_DEPTH
) -> list[DrawdownEpisode]:
    """Peak -> trough -> recovery episodes at least ``min_depth`` deep, oldest first."""
    values = close.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(close.index)
    out: list[DrawdownEpisode] = []
    peak = 0
    i = 1
    n = len(values)
    while i < n:
        if values[i] >= values[peak]:
            peak = i
            i += 1
            continue
        # Under water from i: find recovery (first close >= peak close).
        j = i
        while j < n and values[j] < values[peak]:
            j += 1
        trough = i + int(np.argmin(values[i:j]))
        depth = values[trough] / values[peak] - 1.0
        if depth <= -min_depth:
            recovered = j < n
            out.append(
                DrawdownEpisode(
                    peak_date=dates[peak].date(),
                    trough_date=dates[trough].date(),
                    recovery_date=dates[j].date() if recovered else None,
                    depth=float(depth),
                    sessions_to_trough=trough - peak,
                    recovery_sessions=(j - trough) if recovered else None,
                )
            )
        peak = j
        i = j + 1
    return out


def analyze_drawdown(
    frame: PriceFrame, *, as_of: date | None = None, min_depth: float = DEFAULT_MIN_DEPTH
) -> DrawdownReport:
    """Drawdown report using only sessions dated <= ``as_of`` (default: the last session)."""
    if not 0 < min_depth < 1:
        raise ValueError("min_depth must be in (0, 1)")
    f = truncate(frame, as_of)
    if len(f) == 0:
        raise ValueError(f"no price data for {frame.ticker}")
    close = f.close
    dd = drawdown_series(close)
    current = float(dd.iloc[-1])
    high_pos = int(np.flatnonzero(close.to_numpy() == close.cummax().iloc[-1])[-1])
    episodes = drawdown_episodes(close, min_depth)
    recovered = [e for e in episodes if e.recovered]
    period = Period.of(f.data.index)
    assert period is not None
    return DrawdownReport(
        ticker=f.ticker,
        period=period,
        n_sessions=len(f),
        current_drawdown=current,
        running_high=float(close.iloc[high_pos]),
        running_high_date=f.data.index[high_pos].date(),
        current_percentile=percentile_rank(dd.to_numpy(), current) or 0.0,
        n_as_deep=int(np.count_nonzero(dd.to_numpy() <= current)),
        min_depth=min_depth,
        episodes=episodes,
        n_recovered=len(recovered),
        n_unrecovered=len(episodes) - len(recovered),
        recovery_sessions=Quantiles.of([e.recovery_sessions or 0 for e in recovered]),
        depth=Quantiles.of([e.depth for e in episodes]),
    )
