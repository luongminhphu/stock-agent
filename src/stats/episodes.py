"""Forward returns and independent (non-overlapping) episodes.

Day t is a candidate when its forward return ``close(t + h) / close(t) - 1`` exists (h in
trading sessions = rows). Episodes are picked greedily from the earliest signal day: after an
episode starting at t the next one may start at t + h at the earliest, so the windows
[t, t + h] of two episodes share at most their boundary and no return is counted twice.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def forward_returns(close: pd.Series, horizon: int) -> pd.Series:
    """``close(t + horizon) / close(t) - 1``; NaN for the last ``horizon`` rows."""
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    return close.shift(-horizon) / close - 1.0


def select_episodes(signal: np.ndarray, horizon: int) -> np.ndarray:
    """Positions of non-overlapping episode starts among the True entries of ``signal``."""
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    picked: list[int] = []
    next_allowed = 0
    for pos in np.flatnonzero(signal):
        if pos >= next_allowed:
            picked.append(int(pos))
            next_allowed = int(pos) + horizon
    return np.asarray(picked, dtype=np.int64)


def episode_returns(
    close: pd.Series, signal: pd.Series, horizon: int
) -> tuple[np.ndarray, pd.DatetimeIndex, int]:
    """Returns of independent episodes, their start dates and the number of signal days.

    Only days with a known forward return are eligible (signal days near the end of the data,
    whose outcome is not known yet, are left out of both counts).
    """
    fwd = forward_returns(close, horizon).to_numpy(dtype=float)
    eligible = signal.to_numpy(dtype=bool) & np.isfinite(fwd)
    starts = select_episodes(eligible, horizon)
    index = pd.DatetimeIndex(close.index)
    return fwd[starts], index[starts], int(eligible.sum())


def baseline_returns(close: pd.Series, horizon: int, defined: pd.Series) -> np.ndarray:
    """Unconditional forward returns of every day where the condition is defined.

    Restricting to ``defined`` keeps the baseline on the same period as the condition (no
    warm-up days the condition could never have fired on). Windows overlap on purpose so the
    baseline does not depend on an arbitrary starting phase: its percentiles are unbiased, but
    its ``n`` counts days, not independent episodes.
    """
    fwd = forward_returns(close, horizon).to_numpy(dtype=float)
    return fwd[np.isfinite(fwd) & defined.to_numpy(dtype=bool)]
