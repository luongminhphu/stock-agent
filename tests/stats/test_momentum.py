from __future__ import annotations

import numpy as np

from src.stats.common import Unavailable
from src.stats.momentum import analyze_momentum, chase_outcomes
from tests.stats.factories import assert_plain_summary, frame_from_closes


def _closes(flat: int = 300, hot: int = 20) -> list[float]:
    rng = np.random.default_rng(1)
    c = [100.0]
    for s in rng.choice([-0.005, 0.005], flat - 1):
        c.append(c[-1] * (1 + s))
    for _ in range(hot):
        c.append(c[-1] * 1.01)
    return c


def test_hot_when_last_month_is_top_decile():
    r = analyze_momentum(frame_from_closes(_closes()))
    assert not isinstance(r, Unavailable)
    assert r.is_hot is True and r.current_percentile >= 0.9 and r.window == 20


def test_not_hot_on_flat_series():
    r = analyze_momentum(frame_from_closes(_closes(hot=0)))
    assert not isinstance(r, Unavailable)
    assert r.is_hot is False


def test_short_history_unavailable():
    assert isinstance(analyze_momentum(frame_from_closes(_closes(40, 0))), Unavailable)


def test_as_of_ignores_future():
    f = frame_from_closes(_closes())
    day = f.data.index[299].date()
    assert analyze_momentum(f, as_of=day) == analyze_momentum(frame_from_closes(_closes()[:300]))


def test_chase_outcomes_only_hot_buys():
    f = frame_from_closes(_closes(300, 30))
    idx = f.data.index
    out = chase_outcomes(f, [idx[150].date(), idx[319].date()], horizon=60)
    assert [o.buy_date for o in out] == [idx[319].date()]


def test_chase_outcome_incomplete_before_horizon():
    f = frame_from_closes(_closes(300, 30))
    buy = f.data.index[-11].date()
    (o,) = chase_outcomes(f, [buy])
    assert o.complete is False and o.sessions == 10


def test_chase_skips_dates_outside_data():
    f = frame_from_closes(_closes())
    assert (
        chase_outcomes(
            f,
            [f.data.index[0].date().replace(year=2000), f.data.index[-1].date().replace(year=2100)],
        )
        == []
    )


def test_plain_summary_is_plain():
    r = analyze_momentum(frame_from_closes(_closes()))
    assert not isinstance(r, Unavailable)
    assert_plain_summary(r.plain_summary())
