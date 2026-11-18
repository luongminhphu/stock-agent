"""Event study: what the price did after a list of dated events (any kind).

For an event dated d, the base is the last session strictly before d (the event is not known
at that close), and the return over h sessions is close(base + h) / close(base) - 1, so the
event-day reaction is included. An event is used for horizon h only when base + h is a session
on or before ``as_of`` (no look-ahead); events dated after ``as_of`` are ignored.

Abnormal return (simple market-adjusted) = event return - market return over the same dates;
market closes are taken as of each date (last market session on or before it). Events whose
windows overlap are thinned with ``episodes.select_episodes`` (greedy, earliest first) so no
return is counted twice. The baseline is every day's forward return over the same horizon.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import Period, Quantiles, Unavailable, small_sample_note, summary, truncate
from src.stats.episodes import baseline_returns, select_episodes
from src.stats.frame import PriceFrame
from src.stats.report import SMALL_SAMPLE, Distribution

DEFAULT_HORIZONS: tuple[int, ...] = (1, 5, 20)
MAIN_HORIZON = 20


class AbnormalReturns(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: bool = True
    n: int
    hits: int
    mean: float | None
    quantiles: Quantiles


class EventHorizon(BaseModel):
    model_config = ConfigDict(frozen=True)

    horizon: int
    n_eligible: int
    returns: Distribution
    abnormal: AbnormalReturns | Unavailable
    baseline: Distribution
    event_dates: list[date]

    @property
    def n(self) -> int:
        return self.returns.n

    @property
    def small_sample(self) -> bool:
        return self.n < SMALL_SAMPLE

    @property
    def label(self) -> str:
        return fmt.horizon_label(self.horizon)

    def detail_line(self) -> str:
        r = self.returns
        if r.n == 0 or r.p10 is None or r.p50 is None or r.p90 is None:
            return f"Sau {self.label}: chưa có lần nào đủ dữ liệu."
        line = (
            f"Sau {self.label} ({self.horizon} phiên): {r.hits}/{r.n} lần giá cao hơn; "
            f"P10 {fmt.pct(r.p10)}, P50 {fmt.pct(r.p50)}, P90 {fmt.pct(r.p90)}; mọi ngày: "
            f"{fmt.count(self.baseline.hits)}/{fmt.count(self.baseline.n)} ngày giá cao hơn"
        )
        if isinstance(self.abnormal, AbnormalReturns):
            line += (
                f"; so với thị trường: {self.abnormal.hits}/{self.abnormal.n} lần cao hơn, "
                f"{self.abnormal.quantiles.text()}"
            )
        if self.n_eligible > r.n:
            line += f"; bỏ {self.n_eligible - r.n} lần trùng cửa sổ"
        if self.small_sample:
            line += f"; chỉ {r.n} lần, dưới {SMALL_SAMPLE} nên kém tin cậy"
        return line


class EventStudyReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    event_label: str
    period: Period | None
    n_events_input: int
    n_ignored_after_as_of: int
    horizons: list[EventHorizon]

    def horizon(self, sessions: int) -> EventHorizon:
        for h in self.horizons:
            if h.horizon == sessions:
                return h
        raise KeyError(sessions)

    def plain_summary(self, horizon: int | None = None) -> str:
        by = {h.horizon: h for h in self.horizons}
        h = by[horizon] if horizon is not None else by.get(MAIN_HORIZON, self.horizons[-1])
        r = h.returns
        if self.period is None or r.n == 0 or r.p50 is None:
            return summary(
                f"Chưa có lần {self.event_label} nào của {self.ticker} đã biết kết quả sau {h.label}."
            )
        first = (
            f"{self.period.text().capitalize()}, sau {r.n} lần {self.event_label} của {self.ticker}, "
            f"{r.hits}/{r.n} lần giá cao hơn sau {h.label} (mức giữa {fmt.pct(r.p50)})"
        )
        if isinstance(h.abnormal, AbnormalReturns):
            first += f" và {h.abnormal.hits}/{h.abnormal.n} lần tốt hơn thị trường"
        first += "."
        base = h.baseline
        second = f"Tính mọi ngày cùng giai đoạn thì {fmt.count(base.hits)}/{fmt.count(base.n)} ngày giá cao hơn"
        if base.hit_rate is not None:
            second += f" ({fmt.pct(base.hit_rate, 0, signed=False)})"
        note = small_sample_note(r.n)
        second += f"; {note}." if note else "."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = [h.detail_line() for h in self.horizons]
        if self.n_ignored_after_as_of:
            lines.append(f"Bỏ {self.n_ignored_after_as_of} lần có ngày sau thời điểm tính.")
        return lines

    def warnings(self) -> list[str]:
        if any(h.small_sample for h in self.horizons):
            return [f"Mốc có dưới {SMALL_SAMPLE} lần là mẫu nhỏ, kết quả kém tin cậy."]
        return []


def _base_positions(index: pd.DatetimeIndex, events: Sequence[date]) -> list[int]:
    """Position of the last session strictly before each event (events with none are dropped)."""
    out = {int(index.searchsorted(pd.Timestamp(d), side="left")) - 1 for d in events}
    return sorted(p for p in out if p >= 0)


def _asof_close(market: PriceFrame, days: pd.DatetimeIndex) -> np.ndarray:
    """Market close as of each day; NaN before the first or after the last market session."""
    index = market.data.index
    pos = index.searchsorted(days, side="right") - 1
    closes = market.close.to_numpy(dtype=float)
    inside = (pos >= 0) & (days <= index[-1]) if len(index) else np.zeros(len(days), bool)
    return np.where(inside, closes[np.clip(pos, 0, None)] if len(index) else np.nan, np.nan)


def _horizon(
    f: PriceFrame, m: PriceFrame | None, bases: list[int], h: int
) -> tuple[EventHorizon, list[int]]:
    close = f.close.to_numpy(dtype=float)
    index = f.data.index
    eligible = [b for b in bases if b + h < len(close)]
    signal = np.zeros(len(close), dtype=bool)
    signal[eligible] = True
    starts = select_episodes(signal, h)
    rets = close[starts + h] / close[starts] - 1.0 if len(starts) else np.empty(0)
    abnormal: AbnormalReturns | Unavailable
    if m is None:
        abnormal = Unavailable(reason="Chưa có chuỗi giá thị trường để so sánh.")
    else:
        mk0 = _asof_close(m, index[starts])
        mk1 = _asof_close(m, index[starts + h]) if len(starts) else np.empty(0)
        ab = rets - (mk1 / mk0 - 1.0)
        ab = ab[np.isfinite(ab)]
        abnormal = AbnormalReturns(
            n=int(ab.size),
            hits=int(np.count_nonzero(ab > 0)),
            mean=float(ab.mean()) if ab.size else None,
            quantiles=Quantiles.of(ab),
        )
    defined = pd.Series(True, index=index)
    result = EventHorizon(
        horizon=h,
        n_eligible=len(eligible),
        returns=Distribution.from_returns(rets),
        abnormal=abnormal,
        baseline=Distribution.from_returns(baseline_returns(f.close, h, defined)),
        event_dates=[index[s].date() for s in starts],
    )
    return result, [int(s) for s in starts]


def event_study(
    frame: PriceFrame,
    event_dates: Sequence[date],
    *,
    market: PriceFrame | None = None,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    as_of: date | None = None,
    event_label: str = "sự kiện",
) -> EventStudyReport:
    """Returns after each event vs every day and vs the market, from data dated <= ``as_of``."""
    hs = sorted(set(horizons))
    if not hs or hs[0] < 1:
        raise ValueError("horizons must be positive session counts")
    f = truncate(frame, as_of)
    m = truncate(market, as_of) if market is not None else None
    cutoff = f.end if as_of is None else as_of
    known = [d for d in event_dates if cutoff is not None and d <= cutoff]
    bases = _base_positions(f.data.index, known)
    results: list[EventHorizon] = []
    first_last: list[int] = []
    for h in hs:
        res, starts = _horizon(f, m, bases, h)
        results.append(res)
        if starts:
            first_last.extend([starts[0], starts[-1] + h])
    period = None
    if first_last:
        idx = f.data.index
        period = Period(start=idx[min(first_last)].date(), end=idx[max(first_last)].date())
    return EventStudyReport(
        ticker=f.ticker,
        event_label=event_label,
        period=period,
        n_events_input=len(event_dates),
        n_ignored_after_as_of=len(event_dates) - len(known),
        horizons=results,
    )
