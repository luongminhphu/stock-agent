"""Characterization: thesis health score + tier (used by thesis list / heatmap)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.thesis.models import AssumptionStatus, CatalystStatus, ReviewVerdict, ThesisStatus
from src.thesis.scoring_service import ScoringService, score_tier
from tests.characterization.golden import assert_golden
from tests.thesis.conftest import make_assumption, make_catalyst, make_review, make_thesis


def _thesis(i: int):
    a_st = [AssumptionStatus.VALID, AssumptionStatus.INVALID, AssumptionStatus.UNCERTAIN]
    c_st = [CatalystStatus.PENDING, CatalystStatus.TRIGGERED, CatalystStatus.EXPIRED]
    verdicts = list(ReviewVerdict)
    reviews = [
        make_review(verdicts[(i + k) % len(verdicts)], 0.5 + 0.1 * ((i + k) % 5))
        for k in range(i % 3 + 1)
    ]
    for k, r in enumerate(reviews):
        r.reviewed_at = datetime(2026, 11, 1, tzinfo=UTC) - timedelta(days=k * 7)
    return make_thesis(
        ticker=f"T{i}",
        status=[ThesisStatus.ACTIVE, ThesisStatus.WEAKENING, ThesisStatus.ACTIVE][i % 3],
        entry_price=20_000.0 + i * 1_000,
        stop_loss=None if i % 4 == 0 else 18_000.0 + i * 900,
        target_price=None if i % 5 == 0 else 26_000.0 + i * 1_100,
        assumptions=[make_assumption(status=a_st[(i + k) % 3]) for k in range(i % 4)],
        catalysts=[make_catalyst(status=c_st[(i + k) % 3]) for k in range(i % 3)],
        reviews=reviews,
        thesis_id=i,
    )


def test_scores_and_tiers():
    svc = ScoringService()
    out = []
    for i in range(12):
        total, breakdown = svc.compute_with_breakdown(_thesis(i))
        out.append({"i": i, "total": total, "breakdown": breakdown, "tier": score_tier(total)})
    out.append({"tiers": [score_tier(s) for s in (0, 24.9, 25, 49.9, 50, 74.9, 75, 100)]})
    assert_golden("thesis_scoring", out)
