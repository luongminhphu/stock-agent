"""PR 2E — quantitative thesis invalidation evaluated through StatsService."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from src.stats.common import Unavailable
from src.stats.conditions import PriceVsMA, ReturnOver
from src.stats.invalidation import InvalidationRule
from src.thesis.invalidation_rules import (
    BELIEF_RULES,
    UNQUANTIFIED,
    InvalidationRuleService,
    parse_rule,
)
from src.thesis.plan import BELIEF_TEMPLATES
from tests.thesis.stats_fakes import TODAY, stats_service

ALWAYS = InvalidationRule(
    label="Lợi nhuận 1 phiên từ −100%",
    condition=ReturnOver(lookback=1, op="gte", threshold=-1.0),
)
NEVER = InvalidationRule(
    label="Lợi nhuận 1 phiên từ +1000%",
    condition=ReturnOver(lookback=1, op="gte", threshold=10.0),
)


def test_belief_rules_only_for_known_templates() -> None:
    assert set(BELIEF_RULES) <= set(BELIEF_TEMPLATES)


def test_parse_rule_accepts_model_dict_and_json_text() -> None:
    rule = InvalidationRule(label="Giá dưới MA200", condition=PriceVsMA(window=200, side="below"))
    assert parse_rule(rule) is rule
    assert parse_rule(rule.model_dump(mode="json")) == rule
    assert parse_rule(rule.model_dump_json()) == rule


def test_parse_rule_rejects_free_text_and_forecast_labels() -> None:
    assert parse_rule("Khi câu chuyện tăng trưởng thay đổi") is None
    assert parse_rule("{not json") is None
    bad = {
        "label": "FPT sẽ tăng",
        "condition": {"type": "price_vs_ma", "window": 50, "side": "above"},
    }
    assert parse_rule(bad) is None
    assert parse_rule({"label": "x", "condition": {"type": "story"}}) is None


async def test_rules_evaluated_on_real_stats_service() -> None:
    svc = InvalidationRuleService(stats_service())
    hit, miss, free = await svc.evaluate(
        "FPT", [ALWAYS, NEVER.model_dump_json(), "Khi ngành hết ưu đãi thuế"]
    )
    assert hit.quantified and hit.status == "triggered" and hit.triggered
    assert "đang xảy ra" in hit.summary and hit.detail
    assert miss.status == "not_triggered" and "chưa xảy ra" in miss.summary
    assert not free.quantified and free.status == "unquantified" and UNQUANTIFIED in free.summary
    assert free.rule is None and hit.rule is not None


async def test_rules_use_as_of() -> None:
    svc = InvalidationRuleService(stats_service())
    (check,) = await svc.evaluate("FPT", [ALWAYS], as_of=TODAY.replace(year=2020))
    assert "2020" in check.summary


async def test_unavailable_and_errors_are_unknown_not_raised() -> None:
    class Stats:
        def __init__(self, result: Any) -> None:
            self.result = result

        async def invalidation(self, *_a: Any, **_k: Any) -> Any:
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    (a,) = await InvalidationRuleService(Stats(Unavailable(reason="Chưa có dữ liệu."))).evaluate(
        "FPT", [ALWAYS]
    )
    assert a.status == "unknown" and "Chưa có dữ liệu" in a.summary
    (b,) = await InvalidationRuleService(Stats(RuntimeError("boom"))).evaluate("FPT", [ALWAYS])
    assert b.status == "unknown" and "boom" not in b.summary


async def test_evaluate_thesis_maps_beliefs_and_extra_rules() -> None:
    thesis = SimpleNamespace(
        ticker="fpt",
        assumptions=[
            SimpleNamespace(description="Giá đang trong xu hướng đi lên", check_key="xu_huong_len"),
            SimpleNamespace(description="Lợi nhuận công ty đang tăng", check_key="loi_nhuan_tang"),
        ],
    )
    trend, eps, extra = await InvalidationRuleService(stats_service()).evaluate_thesis(
        thesis, [ALWAYS]
    )
    assert trend.source == "assumption" and trend.label == "Giá đang trong xu hướng đi lên"
    assert trend.quantified and trend.status in ("triggered", "not_triggered")
    assert eps.status == "unquantified"  # no stats.conditions counterpart for EPS growth
    assert extra.source == "rule" and extra.triggered
