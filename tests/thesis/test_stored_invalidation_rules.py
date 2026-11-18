"""Stored quantitative invalidation rules (theses.invalidation_rules, migration 0016)."""

from __future__ import annotations

from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest

from src.stats.conditions import And, PriceVsMA, ReturnOver, ValuationPercentile
from src.stats.invalidation import InvalidationRule
from src.thesis.dtos import ThesisAlreadyClosedError
from src.thesis.invalidation_rules import (
    MAX_RULES,
    UNQUANTIFIED,
    InvalidationRuleService,
    InvalidRuleError,
)
from src.thesis.models import Thesis, ThesisStatus
from src.thesis.service import ThesisService
from tests.thesis.stats_fakes import stats_service

USER = "u-rules"

ALWAYS = InvalidationRule(
    label="Lợi nhuận 1 phiên từ −100%",
    condition=ReturnOver(lookback=1, op="gte", threshold=-1.0),
)
NESTED = InvalidationRule(
    label="Giá Close dưới MA50 và P/E cao",
    condition=And(
        conditions=[
            PriceVsMA(window=50, side="below"),
            ValuationPercentile(field="pe", lookback=40, op="gte", threshold=2 / 3),
        ]
    ),
)


async def _thesis(session: Any, status: ThesisStatus = ThesisStatus.ACTIVE) -> int:
    t = Thesis(user_id=USER, ticker="FPT", title="FPT", status=status)
    session.add(t)
    await session.flush()
    return int(t.id)


async def _reload(session: Any, thesis_id: int) -> Thesis:
    await session.commit()
    session.expire_all()
    t = await session.get(Thesis, thesis_id)
    assert t is not None
    return t


def test_migration_chains_from_previous_head() -> None:
    m = import_module("migrations.versions.0016_thesis_invalidation_rules")
    assert m.down_revision == "0015_market_corporate_actions"
    assert len(m.revision) <= 32  # alembic_version.version_num is VARCHAR(32)


async def test_rules_json_round_trip(session: Any) -> None:
    tid = await _thesis(session)
    svc = ThesisService(session)
    await svc.set_invalidation_rules(tid, USER, [ALWAYS, NESTED.model_dump(mode="json")])
    t = await _reload(session, tid)
    assert isinstance(t.invalidation_rules, list)
    assert [InvalidationRule.model_validate(r) for r in t.invalidation_rules] == [ALWAYS, NESTED]


async def test_json_text_is_accepted_and_empty_list_clears(session: Any) -> None:
    tid = await _thesis(session)
    svc = ThesisService(session)
    await svc.set_invalidation_rules(tid, USER, [ALWAYS.model_dump_json()])
    assert (await _reload(session, tid)).invalidation_rules == [ALWAYS.model_dump(mode="json")]
    await svc.clear_invalidation_rules(tid, USER)
    assert (await _reload(session, tid)).invalidation_rules is None


@pytest.mark.parametrize(
    "bad",
    [
        "Khi câu chuyện tăng trưởng thay đổi",  # free text
        "{not json",
        {"label": "x", "condition": {"type": "story"}},  # unknown condition
        {"label": "FPT sẽ tăng", "condition": {"type": "price_vs_ma", "window": 50}},  # forecast
        {"label": "x", "condition": {"type": "price_vs_ma", "window": 50}, "note": "free"},
        {"label": "Không có điều kiện"},
    ],
)
async def test_invalid_rules_rejected_and_nothing_stored(session: Any, bad: Any) -> None:
    tid = await _thesis(session)
    svc = ThesisService(session)
    await svc.set_invalidation_rules(tid, USER, [ALWAYS])
    with pytest.raises(InvalidRuleError) as exc:
        await svc.set_invalidation_rules(tid, USER, [ALWAYS, bad])
    assert exc.value.index == 1 and "thứ 2" in exc.value.message
    assert (await _reload(session, tid)).invalidation_rules == [ALWAYS.model_dump(mode="json")]


async def test_duplicates_and_too_many_rejected(session: Any) -> None:
    tid = await _thesis(session)
    svc = ThesisService(session)
    with pytest.raises(InvalidRuleError):
        await svc.set_invalidation_rules(tid, USER, [ALWAYS, ALWAYS])
    with pytest.raises(InvalidRuleError):
        await svc.set_invalidation_rules(tid, USER, [ALWAYS] * (MAX_RULES + 1))


async def test_ownership_and_closed_thesis(session: Any) -> None:
    from src.thesis.dtos import ThesisNotFoundError

    tid = await _thesis(session)
    with pytest.raises(ThesisNotFoundError):
        await ThesisService(session).set_invalidation_rules(tid, "someone-else", [ALWAYS])
    closed = await _thesis(session, ThesisStatus.CLOSED)
    with pytest.raises(ThesisAlreadyClosedError):
        await ThesisService(session).set_invalidation_rules(closed, USER, [ALWAYS])


async def test_stored_rules_evaluated_instead_of_templates() -> None:
    thesis = SimpleNamespace(
        ticker="fpt",
        invalidation_rules=[ALWAYS.model_dump(mode="json")],
        assumptions=[
            SimpleNamespace(description="Giá đang trong xu hướng đi lên", check_key="xu_huong_len")
        ],
    )
    checks = await InvalidationRuleService(stats_service()).evaluate_thesis(thesis)
    assert len(checks) == 1
    (check,) = checks
    assert check.source == "rule" and check.quantified and check.triggered
    assert check.rule == ALWAYS.model_dump(mode="json")


async def test_without_stored_rules_templates_are_used() -> None:
    thesis = SimpleNamespace(
        ticker="FPT",
        invalidation_rules=None,
        assumptions=[
            SimpleNamespace(description="Giá đang trong xu hướng đi lên", check_key="xu_huong_len")
        ],
    )
    (check,) = await InvalidationRuleService(stats_service()).evaluate_thesis(thesis)
    assert check.source == "assumption" and check.quantified


async def test_stored_rule_that_no_longer_validates_is_unquantified() -> None:
    thesis = SimpleNamespace(
        ticker="FPT",
        invalidation_rules=[{"label": "Cũ", "condition": {"type": "removed_kind"}}],
        assumptions=[],
    )
    (check,) = await InvalidationRuleService(stats_service()).evaluate_thesis(thesis)
    assert check.status == "unquantified" and UNQUANTIFIED in check.summary
