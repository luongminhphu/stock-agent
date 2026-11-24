"""Stats fields on the screens: brief extremes (today), stored invalidation rules (plan/ticker)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

from src.briefing.extremes import extreme_line
from src.readmodel.plans_screen import plan_rows
from src.readmodel.ticker_screen import TickerScreenQuery, plan_out
from src.readmodel.today_screen import brief_out, extreme_out
from src.stats.common import Period
from src.stats.conditions import ReturnOver
from src.stats.extremes import ExtremeItem
from src.stats.invalidation import InvalidationRule
from tests.thesis.stats_fakes import stats_service

PERIOD = Period(start=date(2016, 1, 4), end=date(2026, 11, 17))


def item(name: str, value: float, side: str, pct: float, n: int, is_percent: bool = True) -> Any:
    return ExtremeItem(
        name=name,
        value=value,
        side=side,  # type: ignore[arg-type]
        percentile=pct,
        p_low=0.05,
        p_high=0.95,
        n=n,
        period=PERIOD,
        is_percent=is_percent,
    )


@pytest.mark.parametrize(
    ("it", "expected"),
    [
        (
            item("VNINDEX: lợi nhuận 20 phiên", -0.085, "low", 12 / 2450, 2450),
            {
                "ticker": "VNINDEX",
                "metric": "VN-Index lợi nhuận 20 phiên",
                "value": "−8,5%",
                "side": "low",
                "band": "≤P5",
                "n": 2450,
            },
        ),
        (
            item("FPT: lợi nhuận 20 phiên", 0.21, "high", 1.0, 2450),
            {"ticker": "FPT", "value": "+21,0%", "side": "high", "band": "≥P95", "n": 2450},
        ),
        (
            item("HPG: khối lượng so với trung bình 20 phiên", 3.4, "high", 0.97, 900, False),
            {"ticker": "HPG", "value": "3,40 lần", "side": "high", "n": 900},
        ),
        (
            item("VNM: biến động 20 phiên", 0.01, "low", 1 / 1500, 1500),
            {"ticker": "VNM", "side": "low", "n": 1500},
        ),
    ],
)
def test_extreme_out_reads_back_every_briefing_line_form(it: Any, expected: dict) -> None:
    line = extreme_line(it)
    out = extreme_out(line)
    assert out["line"] == line
    assert out["period"] == "từ 01/2016 đến 11/2026"
    assert out["frequency"] and out["frequency"] in line
    for k, v in expected.items():
        assert out[k] == v, k


def test_extreme_out_unreadable_line_keeps_text_only() -> None:
    out = extreme_out("Một dòng không theo mẫu")
    assert out["line"] == "Một dòng không theo mẫu"
    assert all(out[k] is None for k in out if k != "line")


def test_brief_out_new_brief_has_extremes_and_no_sentiment() -> None:
    line = extreme_line(item("FPT: lợi nhuận 20 phiên", 0.21, "high", 1.0, 2450))
    b = brief_out(
        {
            "id": 3,
            "headline": "1/12 chỉ số đang ở mức cực đoan",
            "sentiment": "UNCERTAIN",
            "extremes": [line],
            "summary_source": "rules",
        }
    )
    assert b is not None
    assert b["format"] == "extremes" and b["sentiment"] is None
    assert b["summary_source"] == "rules"
    assert [e["ticker"] for e in b["extremes"]] == ["FPT"]


def test_brief_out_legacy_snapshot_keeps_sentiment() -> None:
    b = brief_out({"id": 1, "headline": "Cũ", "sentiment": "BULLISH"})
    assert b is not None
    assert b["format"] == "legacy" and b["sentiment"] == "BULLISH"
    assert b["extremes"] == [] and b["summary_source"] is None


# ── stored invalidation rules ────────────────────────────────────────────────

ALWAYS = InvalidationRule(
    label="Lợi nhuận 1 phiên từ −100%",
    condition=ReturnOver(lookback=1, op="gte", threshold=-1.0),
)


@dataclass
class Th:
    id: int
    plan_light: str | None = "vang"
    ticker: str = "FPT"
    title: str = "Kế hoạch"
    plan_reasons: str | None = None
    plan_summary: str | None = None
    actual_entry_price: float | None = None
    entry_price: float | None = 118000
    stop_loss: float | None = 108000
    target_price: float | None = 138000
    review_by: date | None = None
    plan_checked_at: Any = None
    invalidation_rules: Any = field(default_factory=list)


def test_plan_payloads_carry_stored_rules() -> None:
    rule = ALWAYS.model_dump(mode="json")
    th = Th(1, invalidation_rules=[rule, "garbage"])
    p = plan_out([th])
    assert p is not None
    assert p["invalidation_rules"] == [{"label": ALWAYS.label, "condition": rule["condition"]}]
    assert p["invalidation"] is None
    row = plan_rows([th])[0]
    assert row["invalidation_rules"] == p["invalidation_rules"] and row["invalidation"] is None
    empty = plan_out([Th(2, invalidation_rules=None)])
    assert empty is not None and empty["invalidation_rules"] == []


class _Q(TickerScreenQuery):
    def __init__(self, theses: list[Any], stats: Any) -> None:
        super().__init__(lambda: None, None, None, None, stats)
        self._theses = theses

    async def _quote(self, t: str) -> Any:
        return None

    async def _evidence(self, t: str) -> Any:
        return None

    async def _candles(self, t: str) -> list[dict[str, Any]]:
        return []

    async def _plans(self, user_id: str, t: str) -> list[Any]:
        return self._theses

    async def _positions(self, user_id: str, t: str) -> list[Any]:
        return []

    async def _journal(self, user_id: str, t: str) -> list[Any]:
        return []

    async def _watched(self, user_id: str, t: str) -> bool:
        return False

    async def _stories(self, *a: Any) -> list[dict[str, Any]]:
        return []


async def test_ticker_screen_evaluates_stored_rules() -> None:
    th = Th(1, invalidation_rules=[ALWAYS.model_dump(mode="json")])
    data, partial = await _Q([th], stats_service()).run("u", "FPT")
    assert partial == []
    checks = data["plan"]["invalidation"]
    assert [c["status"] for c in checks] == ["triggered"]
    assert checks[0]["quantified"] is True and checks[0]["source"] == "rule"
    assert checks[0]["summary"] and isinstance(checks[0]["detail"], list)


async def test_ticker_screen_without_stats_or_rules_leaves_invalidation_null() -> None:
    rules = [ALWAYS.model_dump(mode="json")]
    data, _ = await _Q([Th(1, invalidation_rules=rules)], None).run("u", "FPT")
    assert data["plan"]["invalidation"] is None
    data, _ = await _Q([Th(1)], stats_service()).run("u", "FPT")
    assert data["plan"]["invalidation"] is None


async def test_ticker_screen_failing_rule_evaluation_is_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.thesis import invalidation_rules as mod

    async def boom(self: Any, *a: Any, **k: Any) -> Any:
        raise RuntimeError("secret-token-123")

    monkeypatch.setattr(mod.InvalidationRuleService, "evaluate", boom)
    th = Th(1, invalidation_rules=[ALWAYS.model_dump(mode="json")])
    data, partial = await _Q([th], stats_service()).run("u", "FPT")
    assert partial == ["invalidation"]
    assert data["plan"]["invalidation"] is None and data["plan"]["id"] == 1
    assert "secret-token" not in repr(data)
