"""``conditional_returns``: what happened after a condition held, versus every day.

Pure function: all data comes in as arguments (frames, PIT fundamentals, market index frame);
nothing is fetched or stored.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from src.stats.conditions import Condition, EvalContext
from src.stats.episodes import baseline_returns, episode_returns, forward_returns
from src.stats.frame import PriceFrame
from src.stats.pit import PitFundamentals
from src.stats.report import ConditionalReturns, HorizonStats

DEFAULT_HORIZONS: tuple[int, ...] = (5, 20, 60, 250)


@dataclass(frozen=True)
class Universe:
    """A named basket of tickers. Results over a universe always carry ``survivorship_bias``
    while delisted tickers are not loaded (owner decision 18/11/2026)."""

    name: str
    tickers: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.tickers:
            raise ValueError("Universe needs at least one ticker")


@dataclass
class _Pool:
    episodes: list[np.ndarray] = field(default_factory=list)
    baseline: list[np.ndarray] = field(default_factory=list)
    n_days: int = 0
    starts: list[date] = field(default_factory=list)
    ends: list[date] = field(default_factory=list)


def conditional_returns(
    target: str | Universe,
    condition: Condition,
    *,
    frames: Mapping[str, PriceFrame],
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    fundamentals: Mapping[str, PitFundamentals] | None = None,
    market: PriceFrame | None = None,
    data_warnings: Sequence[str] = (),
) -> ConditionalReturns:
    """Forward returns after ``condition`` held, per horizon, against the baseline.

    For a universe, episodes are independent within each ticker and pooled across tickers;
    the baseline pools every eligible day of every ticker. Tickers without a frame are listed
    in ``missing_tickers``; a single ticker without a frame raises ``KeyError``.
    """
    hs = _check_horizons(horizons)
    is_universe = isinstance(target, Universe)
    tickers = list(target.tickers) if isinstance(target, Universe) else [target]
    if not is_universe and target not in frames:
        raise KeyError(f"no price frame for {target}")
    present = [t for t in tickers if t in frames]
    missing = [t for t in tickers if t not in frames]
    pools = {h: _Pool() for h in hs}
    by_ticker: dict[str, dict[int, int]] = {}
    for ticker in present:
        frame = frames[ticker]
        ctx = EvalContext(fundamentals=(fundamentals or {}).get(ticker), market=market)
        raw, defined = condition.signal(frame, ctx)
        signal = (raw & defined).astype(bool)
        by_ticker[ticker] = {h: _collect(frame, signal, defined, h, pools[h]) for h in hs}
    stats = [
        HorizonStats.build(
            h,
            _concat(p.episodes),
            p.n_days,
            _concat(p.baseline),
            (min(p.starts, default=None), max(p.ends, default=None)),
        )
        for h, p in pools.items()
    ]
    return ConditionalReturns(
        target=target.name if isinstance(target, Universe) else target,
        is_universe=is_universe,
        tickers=present,
        missing_tickers=missing,
        condition=condition,
        condition_label=condition.label_vi(),
        horizons=stats,
        n_episodes_by_ticker=by_ticker,
        survivorship_bias=is_universe,
        data_warnings=list(data_warnings),
    )


def _check_horizons(horizons: Sequence[int]) -> list[int]:
    hs = sorted(set(horizons))
    if not hs or hs[0] < 1:
        raise ValueError("horizons must be positive session counts")
    return hs


def _collect(
    frame: PriceFrame, signal: pd.Series, defined: pd.Series, horizon: int, pool: _Pool
) -> int:
    """Add one ticker's episodes and baseline to ``pool``; return its episode count."""
    close = frame.close
    returns, _, n_days = episode_returns(close, signal, horizon)
    pool.episodes.append(returns)
    pool.baseline.append(baseline_returns(close, horizon, defined))
    pool.n_days += n_days
    known = np.isfinite(forward_returns(close, horizon).to_numpy()) & defined.to_numpy(bool)
    positions = np.flatnonzero(known)
    if len(positions):
        index = frame.data.index
        pool.starts.append(index[positions[0]].date())
        pool.ends.append(index[positions[-1] + horizon].date())
    return int(returns.size)


def _concat(parts: list[np.ndarray]) -> np.ndarray:
    return np.concatenate(parts) if parts else np.empty(0, dtype=float)
