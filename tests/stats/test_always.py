"""Always: the unconditional Base rate as a declarative condition."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.stats.conditions import Always, EvalContext, parse_condition
from src.stats.frame import PriceFrame
from src.stats.language import check_plain_language
from src.stats.returns import conditional_returns


def _frame(n: int = 600) -> PriceFrame:
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.02, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    df = pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": 1e6}, index=idx
    )
    return PriceFrame("FPT", df)


def test_always_is_true_and_defined_on_every_session() -> None:
    f = _frame()
    raw, defined = Always().signal(f, EvalContext())
    assert raw.all() and defined.all() and len(raw) == len(f.close)


def test_always_parses_and_reads_naturally() -> None:
    c = parse_condition({"type": "always"})
    assert isinstance(c, Always)
    r = conditional_returns("FPT", c, frames={"FPT": _frame()}, horizons=(20,))
    text = r.plain_summary()
    assert "xét mọi phiên" in text and "−100%" not in text
    check_plain_language(text)
    h = r.horizon(20)
    # non-overlapping episodes, one horizon apart, over the defined window
    assert h.n_episodes == (600 - 20) // 20 + 1 or h.n_episodes == (600 - 20) // 20
