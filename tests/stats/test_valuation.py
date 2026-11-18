"""Valuation percentile with point-in-time fundamentals, own history and sector peers."""

from __future__ import annotations

from datetime import date

import pytest

from src.stats import FundamentalSnapshot, PitFundamentals
from src.stats.common import Unavailable
from src.stats.valuation import FieldValuation, OwnHistory, PeerComparison, analyze_valuation
from tests.stats.factories import assert_plain_summary, quarterly_pe


def _pit(values: list[tuple[date, float | None]], field: str = "pe") -> PitFundamentals:
    return PitFundamentals(
        FundamentalSnapshot(published_on=d, values={} if v is None else {field: v})
        for d, v in values
    )


OWN = [
    (date(2014, 5, 15), 50.0),  # older than 10 years at the as-of date below: excluded
    (date(2023, 5, 15), 10.0),
    (date(2023, 8, 14), 12.0),
    (date(2023, 11, 14), 8.0),
    (date(2024, 2, 14), 15.0),
    (date(2024, 5, 15), 11.0),
    (date(2024, 8, 14), 30.0),  # published after as_of: invisible
]
AS_OF = date(2024, 6, 1)


def test_own_and_peer_percentiles_by_hand():
    peers = {
        "AAA": _pit(OWN),  # the ticker itself is skipped among peers
        "BBB": _pit([(date(2024, 5, 10), 9.0)]),
        "CCC": _pit([(date(2024, 5, 10), 20.0)]),
        "DDD": _pit([(date(2024, 5, 10), -4.0)]),  # loss-making: no P/E ordering
        "EEE": _pit([(date(2024, 7, 1), 5.0)]),  # not published yet
    }
    rep = analyze_valuation("AAA", _pit(OWN), AS_OF, peers=peers)
    pe = rep.fields["pe"]
    assert isinstance(pe, FieldValuation)
    assert pe.current == 11.0 and pe.published_on == date(2024, 5, 15)
    assert isinstance(pe.own, OwnHistory)
    # History 10, 12, 8, 15, 11: values <= 11 are 10, 8, 11 -> 3/5.
    assert pe.own.quantiles.n == 5 and pe.own.n_lower_or_equal == 3
    assert pe.own.percentile == pytest.approx(0.6)
    assert pe.own.period.start == date(2023, 5, 15)
    assert isinstance(pe.peers, PeerComparison)
    assert pe.peers.n_peers == 2 and pe.peers.n_lower_or_equal == 1
    assert pe.peers.median == pytest.approx(14.5)
    assert pe.peers.missing_peers == ["DDD", "EEE"]
    assert isinstance(rep.fields["pb"], Unavailable)  # no P/B in the data
    text = rep.plain_summary()
    assert_plain_summary(text)
    assert "3/5" in text and "1/2" in text
    assert any("kém tin cậy" in w for w in rep.warnings())
    assert any("ước tính" in w for w in rep.warnings())


def test_no_look_ahead_on_publication_dates():
    # OWN ends with a snapshot published after AS_OF: dropping it changes nothing.
    full = analyze_valuation("AAA", _pit(OWN), AS_OF)
    assert full == analyze_valuation("AAA", _pit(OWN[:-1]), AS_OF)
    changed = [*OWN[:-1], (date(2024, 8, 14), 1.0), (date(2025, 1, 1), 99.0)]
    assert full == analyze_valuation("AAA", _pit(changed), AS_OF)
    # The latest visible snapshot (31/05) carries no P/E: no value is shown, none is guessed.
    hidden = analyze_valuation("AAA", _pit([*OWN[:-1], (date(2024, 5, 31), None)]), AS_OF)
    assert isinstance(hidden.fields["pe"], Unavailable)


def test_unavailable_paths_and_long_history():
    none = analyze_valuation("AAA", None, AS_OF)
    assert all(isinstance(v, Unavailable) for v in none.fields.values())
    assert_plain_summary(none.plain_summary())
    one = analyze_valuation("AAA", _pit([(date(2024, 1, 1), 10.0)]), AS_OF)
    pe = one.fields["pe"]
    assert isinstance(pe, FieldValuation)
    assert isinstance(pe.own, Unavailable) and isinstance(pe.peers, Unavailable)
    assert_plain_summary(one.plain_summary())
    full = analyze_valuation("AAA", quarterly_pe(0, 48), date(2029, 1, 1))
    assert isinstance(full.fields["pb"], FieldValuation)
    assert_plain_summary(full.plain_summary())
    assert len(full.detail_lines()) == 6
