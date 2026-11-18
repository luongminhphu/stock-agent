"""Correlation, HHI, block bootstrap (seeded) and crisis replay."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.stats.common import Unavailable
from src.stats.portfolio import (
    CRISIS_WINDOWS,
    CrisisOutcome,
    CrisisWindow,
    block_bootstrap_paths,
    bootstrap_portfolio,
    correlation_matrix,
    crisis_replay,
    max_drawdown,
    portfolio_daily_returns,
    sector_concentration,
)
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)


def _from_returns(r: np.ndarray, ticker: str, index: pd.DatetimeIndex | None = None):
    return frame_from_closes(100 * np.cumprod(np.r_[1.0, 1 + r]), ticker=ticker, index=index)


def test_correlation_by_construction():
    r = np.random.default_rng(0).normal(0, 0.01, 299)
    frames = {
        "A": _from_returns(r, "A"),
        "B": _from_returns(2 * r, "B"),
        "C": _from_returns(-r, "C"),
    }
    rep = correlation_matrix(frames, lookback=None)
    m = np.array(rep.matrix)
    assert rep.tickers == ["A", "B", "C"] and rep.n_days == 299
    assert m[0, 1] == pytest.approx(1.0) and m[0, 2] == pytest.approx(-1.0)
    assert rep.highest_pair is not None and rep.highest_pair[:2] == ("A", "B")
    assert rep.mean_pairwise == pytest.approx(-1 / 3)
    assert correlation_matrix(frames, lookback=100).n_days == 100
    assert_plain_summary(rep.plain_summary())


def test_correlation_aligns_dates_and_flags_short_history():
    a = random_frame(300, seed=1, ticker="A")
    b = random_frame(300, seed=2, ticker="B", start="2018-06-01")
    rep = correlation_matrix({"A": a, "B": b}, lookback=None)
    common = a.data.index.intersection(b.data.index)
    assert rep.n_days == len(common) - 1
    short = correlation_matrix({"A": a.until(date(2018, 1, 20)), "B": a.until(date(2018, 1, 20))})
    assert short.warnings()
    assert_plain_summary(short.plain_summary())
    with pytest.raises(ValueError):
        correlation_matrix({"A": a})


def test_hhi_by_hand():
    rep = sector_concentration(
        {"A": 50, "B": 30, "C": 20, "D": 0}, {"A": "Ngân hàng", "B": "Ngân hàng", "C": "Công nghệ"}
    )
    # Shares: Ngân hàng 0,8, Công nghệ 0,2, D has no weight -> HHI = 0,64 + 0,04 = 0,68.
    assert rep.sector_shares == pytest.approx({"Ngân hàng": 0.8, "Công nghệ": 0.2})
    assert rep.hhi == pytest.approx(0.68)
    assert rep.effective_sectors == pytest.approx(1 / 0.68)
    assert (rep.top_sector, rep.top_share) == ("Ngân hàng", pytest.approx(0.8))
    assert_plain_summary(rep.plain_summary())
    unknown = sector_concentration({"A": 1, "X": 1}, {"A": "Ngân hàng"})
    assert unknown.unclassified == ["X"] and unknown.hhi == pytest.approx(0.5)
    assert_plain_summary(unknown.plain_summary())
    with pytest.raises(ValueError):
        sector_concentration({"A": -1, "B": 2}, {})


def test_block_bootstrap_uses_consecutive_blocks():
    returns = np.arange(100, dtype=float)
    paths = block_bootstrap_paths(returns, 25, n_paths=50, block=10, seed=3)
    assert paths.shape == (50, 25)
    for row in paths:
        for start in range(0, 25, 10):
            chunk = row[start : start + 10]
            assert (np.diff(chunk) == 1).all()


def test_bootstrap_reproducible_and_ordered():
    frames = {
        "A": random_frame(800, seed=1, ticker="A"),
        "B": random_frame(800, seed=2, ticker="B"),
    }
    w = {"A": 60, "B": 40}
    a = bootstrap_portfolio(frames, w, n_paths=2000, seed=7)
    assert a == bootstrap_portfolio(frames, w, n_paths=2000, seed=7)
    assert a != bootstrap_portfolio(frames, w, n_paths=2000, seed=8)
    for h in a.horizons:
        assert h.p5 <= h.p50 <= h.p95
        assert 0 <= h.n_loss <= h.n_paths
    assert a.weights == pytest.approx({"A": 0.6, "B": 0.4})
    assert a.horizons[-1].small_sample  # 799 days / 250 < 30 windows
    assert_plain_summary(a.plain_summary())
    assert_plain_summary(a.plain_summary(20))


def test_bootstrap_constant_returns_by_hand():
    frame = _from_returns(np.full(99, 0.001), "A")
    rep = bootstrap_portfolio({"A": frame}, {"A": 1}, horizons=(10,), n_paths=100)
    h = rep.horizons[0]
    assert h.p5 == pytest.approx(1.001**10 - 1) and h.p95 == pytest.approx(1.001**10 - 1)
    assert h.n_loss == 0


def test_bootstrap_no_look_ahead():
    frames = {
        "A": random_frame(900, seed=1, ticker="A"),
        "B": random_frame(900, seed=2, ticker="B"),
    }
    t = frames["A"].data.index[700].date()
    cut = {k: perturb_after(f, t) for k, f in frames.items()}
    w = {"A": 1, "B": 1}
    assert bootstrap_portfolio(frames, w, as_of=t, n_paths=500) == bootstrap_portfolio(
        cut, w, as_of=t, n_paths=500
    )
    assert correlation_matrix(frames, as_of=t) == correlation_matrix(cut, as_of=t)


def test_portfolio_daily_returns_weighted():
    a = _from_returns(np.full(9, 0.01), "A")
    b = _from_returns(np.full(9, -0.02), "B")
    port = portfolio_daily_returns({"A": a, "B": b}, {"A": 3, "B": 1})
    assert port.tolist() == pytest.approx([0.75 * 0.01 + 0.25 * -0.02] * 9)
    with pytest.raises(KeyError):
        portfolio_daily_returns({"A": a}, {"A": 1, "Z": 1})


def test_crisis_windows_are_documented_constants():
    assert [w.key for w in CRISIS_WINDOWS] == ["2008", "2011", "2018", "2020", "2022"]
    assert all(w.start < w.end for w in CRISIS_WINDOWS)
    # Peak/trough closes of VN-Index (VCI daily history, checked 18/11/2026).
    assert [(w.start, w.end) for w in CRISIS_WINDOWS] == [
        (date(2007, 10, 3), date(2009, 2, 24)),
        (date(2011, 2, 9), date(2012, 1, 6)),
        (date(2018, 4, 9), date(2018, 7, 11)),
        (date(2020, 1, 22), date(2020, 3, 24)),
        (date(2022, 4, 4), date(2022, 11, 15)),
    ]


def test_crisis_replay_by_hand_with_proxy():
    window = CrisisWindow(key="t", label="Thử", start=date(2020, 1, 6), end=date(2020, 1, 10))
    idx = pd.bdate_range("2020-01-01", "2020-01-15", name="date")
    flat = frame_from_closes([100.0] * len(idx), ticker="A", index=idx)
    # B inside the window (06..10/01): 100, 50, 75, 75, 75.
    b_closes = [100, 100, 100, 100, 50, 75, 75, 75, 75, 75, 75]
    index_frame = frame_from_closes(b_closes, ticker="VNINDEX", index=idx)
    frames = {"A": flat, "VNINDEX": index_frame}
    rep = crisis_replay(frames, {"A": 1, "B": 1}, proxies={"B": "VNINDEX"}, windows=[window])
    out = rep.results[0].outcome
    assert isinstance(out, CrisisOutcome)
    # Value = 0,5 + 0,5 * B/100: 1 -> 0,75 -> 0,875; max drawdown −25%, total −12,5%.
    assert out.max_drawdown == pytest.approx(-0.25)
    assert out.total_return == pytest.approx(-0.125)
    assert out.proxied == {"B": "VNINDEX"}
    assert_plain_summary(rep.plain_summary())
    missing = crisis_replay(frames, {"A": 1, "B": 1}, windows=[window])
    assert isinstance(missing.results[0].outcome, Unavailable)
    assert_plain_summary(missing.plain_summary())


def test_crisis_replay_default_windows_partial_history():
    frame = random_frame(2000, seed=3, ticker="A", start="2017-01-02")
    rep = crisis_replay({"A": frame}, {"A": 1})
    by_key = {r.window.key: r.outcome for r in rep.results}
    assert isinstance(by_key["2008"], Unavailable) and isinstance(by_key["2011"], Unavailable)
    assert isinstance(by_key["2020"], CrisisOutcome) and by_key["2020"].max_drawdown <= 0
    assert_plain_summary(rep.plain_summary())
    assert len(rep.detail_lines()) == 5


def test_max_drawdown():
    assert max_drawdown(np.array([1.0, 1.2, 0.9, 1.3, 1.04])) == pytest.approx(-0.25)
    assert max_drawdown(np.array([])) == 0.0
