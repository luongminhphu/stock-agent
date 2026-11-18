"""Realised-volatility regime of one ticker and what followed in each regime.

- Realised volatility(t) = standard deviation (ddof=1) of the last ``window`` daily log returns,
  annualised with sqrt(250) (about 250 sessions a year on HOSE/HNX).
- Rank(t) = share of all volatility values up to t that are <= vol(t) (expanding, causal).
  Defined once ``min_history`` volatility values exist.
- Regime: ``thấp`` when rank <= 1/3, ``cao`` when rank > 2/3, ``bình thường`` otherwise (terciles
  of the ticker's own history known at t).
- Forward returns per regime reuse the engine rules (independent episodes, baseline of every
  day where the regime is defined) through ``common.horizon_stats``.
"""

from __future__ import annotations

from bisect import bisect_right, insort
from collections.abc import Sequence
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import Period, horizon_stats, small_sample_note, summary, truncate
from src.stats.frame import PriceFrame
from src.stats.report import HorizonStats

Regime = Literal["thấp", "bình thường", "cao"]
REGIMES: tuple[Regime, ...] = ("thấp", "bình thường", "cao")
TRADING_DAYS_PER_YEAR = 250
DEFAULT_WINDOW = 20
DEFAULT_MIN_HISTORY = 250
DEFAULT_HORIZONS: tuple[int, ...] = (20, 60)
MAIN_HORIZON = 20


class RegimeOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    regime: Regime
    horizons: list[HorizonStats]

    def horizon(self, sessions: int) -> HorizonStats:
        for h in self.horizons:
            if h.horizon == sessions:
                return h
        raise KeyError(sessions)


class VolRegimeReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    period: Period
    window: int
    current_vol: float
    current_percentile: float
    regime: Regime
    n_history: int
    outcomes: list[RegimeOutcome]

    def outcome(self, regime: Regime) -> RegimeOutcome:
        return next(o for o in self.outcomes if o.regime == regime)

    def _main(self) -> HorizonStats:
        hs = self.outcome(self.regime).horizons
        return next((h for h in hs if h.horizon == MAIN_HORIZON), hs[0])

    def plain_summary(self) -> str:
        first = (
            f"Ngày {fmt.day(self.period.end)}, biến động {self.window} phiên của {self.ticker} là "
            f"{fmt.pct(self.current_vol, signed=False)}/năm, cao hơn hoặc bằng "
            f"{fmt.pct(self.current_percentile, 0, signed=False)} số phiên {self.period.text()} "
            f"(mức {self.regime})."
        )
        h = self._main()
        if h.n_episodes == 0 or h.p50 is None:
            second = f"Chưa có lần nào ở mức {self.regime} mà đã biết kết quả sau {h.label}."
        else:
            base = h.baseline
            second = (
                f"Những lần biến động ở mức {self.regime}, {h.hits_text} (mức giữa "
                f"{fmt.pct(h.p50)}), so với {fmt.count(base.hits)}/{fmt.count(base.n)} ngày khi "
                "tính mọi ngày"
            )
            note = small_sample_note(h.n_episodes)
            second += f"; {note}." if note else "."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = [
            f"Biến động thực tế {self.window} phiên (năm hoá): {fmt.pct(self.current_vol, signed=False)}; "
            f"percentile {fmt.pct(self.current_percentile, 0, signed=False)} trên "
            f"{fmt.count(self.n_history)} phiên."
        ]
        for o in self.outcomes:
            lines.extend(f"Mức {o.regime} — {h.detail_line()}" for h in o.horizons)
        return lines

    def warnings(self) -> list[str]:
        if any(h.small_sample for o in self.outcomes for h in o.horizons):
            return ["Mốc có dưới 30 lần là mẫu nhỏ, kết quả kém tin cậy."]
        return []


def realized_vol(close: pd.Series, window: int = DEFAULT_WINDOW) -> pd.Series:
    """Annualised rolling standard deviation of daily log returns (causal)."""
    log_ret = np.log(close).diff()
    vol: pd.Series = log_ret.rolling(window, min_periods=window).std(ddof=1)
    return vol * np.sqrt(TRADING_DAYS_PER_YEAR)


def expanding_rank(values: pd.Series, min_history: int) -> pd.Series:
    """Share of the defined values up to t that are <= value(t); NaN before ``min_history``."""
    seen: list[float] = []
    out = np.full(len(values), np.nan)
    for i, v in enumerate(values.to_numpy(dtype=float)):
        if not np.isfinite(v):
            continue
        insort(seen, v)
        if len(seen) >= min_history:
            out[i] = bisect_right(seen, v) / len(seen)
    return pd.Series(out, index=values.index)


def regime_of(rank: float) -> Regime:
    if rank <= 1 / 3:
        return "thấp"
    if rank > 2 / 3:
        return "cao"
    return "bình thường"


def analyze_vol_regime(
    frame: PriceFrame,
    *,
    as_of: date | None = None,
    window: int = DEFAULT_WINDOW,
    min_history: int = DEFAULT_MIN_HISTORY,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
) -> VolRegimeReport:
    """Current regime and forward returns per regime, from sessions dated <= ``as_of``."""
    f = truncate(frame, as_of)
    vol = realized_vol(f.close, window)
    rank = expanding_rank(vol, min_history)
    defined = rank.notna()
    if not defined.any() or not np.isfinite(rank.iloc[-1]):
        raise ValueError(
            f"{frame.ticker}: need at least {min_history + window} sessions for a volatility regime"
        )
    regimes = rank.map(lambda r: regime_of(r) if np.isfinite(r) else None)
    hs = sorted(set(horizons))
    outcomes = [
        RegimeOutcome(
            regime=r,
            horizons=[horizon_stats(f, (regimes == r) & defined, defined, h) for h in hs],
        )
        for r in REGIMES
    ]
    hist = vol.dropna()
    period = Period.of(hist.index)
    assert period is not None
    current_rank = float(rank.iloc[-1])
    return VolRegimeReport(
        ticker=f.ticker,
        period=period,
        window=window,
        current_vol=float(vol.iloc[-1]),
        current_percentile=current_rank,
        regime=regime_of(current_rank),
        n_history=len(hist),
        outcomes=outcomes,
    )
