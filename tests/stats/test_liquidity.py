"""ADTV, sessions to exit, ceiling/floor counts, foreign room (hand-computed)."""

from __future__ import annotations

import numpy as np
import pytest

from src.stats.common import Unavailable
from src.stats.liquidity import (
    ExitEstimate,
    ForeignRoom,
    adtv,
    analyze_liquidity,
    limit_counts,
    sessions_to_exit,
)
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)


def test_adtv_and_sessions_to_exit_by_hand():
    # 40 sessions at 10.000 x 1.000 shares, then 20 at 20.000 x 1.000 -> 1e7 then 2e7 VND/session.
    closes = [10_000.0] * 40 + [20_000.0] * 20
    frame = frame_from_closes(closes, volumes=[1000.0] * 60)
    assert adtv(frame, 20) == pytest.approx(2e7)
    assert adtv(frame, 60) == pytest.approx((40 * 1e7 + 20 * 2e7) / 60)
    assert adtv(frame, 61) is None
    # Lower ADTV (60 sessions, 1.333e7) * 20% = 2.667e6 per session; 1e8 / 2.667e6 = 37.5 -> 38.
    rep = analyze_liquidity(frame, "HOSE", position_value=1e8)
    assert isinstance(rep.exit, ExitEstimate)
    assert rep.exit.adtv_used == pytest.approx(rep.adtv60)
    assert rep.exit.sessions == 38
    assert sessions_to_exit(1e8, 1e7, 0.2) == 50
    assert sessions_to_exit(0, 1e7, 0.2) == 0
    assert_plain_summary(rep.plain_summary())


def test_limit_counts_by_exchange():
    # Changes: +7%, +6,6%, +6%, −6,9%, −10%, +14,8%
    moves = [0.07, 0.066, 0.06, -0.069, -0.10, 0.148]
    closes = list(10_000 * np.cumprod([1.0, *[1 + m for m in moves]]))
    frame = frame_from_closes(closes)
    assert limit_counts(frame, 0.07) == (6, 3, 2)  # +7, +6,6, +14,8 / −6,9, −10
    assert limit_counts(frame, 0.10) == (6, 1, 1)  # +14,8 / −10
    assert limit_counts(frame, 0.15) == (6, 1, 0)  # +14,8 within 0,5 point of 15%
    assert limit_counts(frame, 0.07, lookback=2) == (2, 1, 1)
    rep = analyze_liquidity(frame, "HNX")
    assert (rep.limit, rep.ceiling_sessions, rep.floor_sessions) == (0.10, 1, 1)


def test_unavailable_parts():
    rep = analyze_liquidity(frame_from_closes([10_000.0] * 10), "UPCOM", position_value=1e9)
    assert rep.adtv20 is None
    assert isinstance(rep.exit, Unavailable)
    assert isinstance(rep.foreign_room, Unavailable)
    assert rep.warnings()  # fewer than 250 sessions
    assert_plain_summary(rep.plain_summary())
    no_position = analyze_liquidity(random_frame(300), "HOSE")
    assert isinstance(no_position.exit, Unavailable)
    with_room = analyze_liquidity(random_frame(300), "HOSE", foreign_room=0.12)
    assert isinstance(with_room.foreign_room, ForeignRoom)
    assert any("Room ngoại còn lại" in line for line in with_room.detail_lines())
    with pytest.raises(ValueError):
        analyze_liquidity(random_frame(300), "HOSE", participation=0)


def test_no_look_ahead():
    frame = random_frame(800, seed=6)
    t = frame.data.index[500].date()
    a = analyze_liquidity(frame, "HOSE", as_of=t, position_value=2e9)
    assert a == analyze_liquidity(perturb_after(frame, t), "HOSE", as_of=t, position_value=2e9)
    assert a.period.end == t
