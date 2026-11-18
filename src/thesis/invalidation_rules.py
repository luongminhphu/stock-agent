"""Quantitative thesis invalidation ("khi nào tôi sai?") evaluated through StatsService (PR 2E).

Owner: thesis segment.

A thesis's beliefs (``assumptions``) are free text, optionally tied to a numeric template
(``check_key``, ``thesis.plan.BELIEF_TEMPLATES``). This module turns what can be measured into
``stats.invalidation.InvalidationRule`` (a ``stats.conditions`` Condition + a label) and asks
``market.StatsService.invalidation`` whether the rule holds today. Anything else is reported as
"chưa định lượng" instead of being guessed.

Sources of rules:
    - Rules stored on the thesis (``Thesis.invalidation_rules``, migration 0016), written only
      through ``ThesisService.set_invalidation_rules`` after ``validate_rules``: free text is
      rejected on write. When a thesis has stored rules they replace the template mapping.
    - ``BELIEF_RULES``: the belief templates that have an exact (or close, documented)
      ``Condition`` counterpart; the rule is the condition under which the belief is wrong.
      Used only when the thesis has no stored rule.
    - Explicit rules passed by the caller (``InvalidationRule``, its JSON dict or JSON text);
      free text passed here is flagged "chưa định lượng".

No DB writes, no AI. Plan lights (``thesis.plan``) are unchanged.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.platform.logging import get_logger
from src.stats.common import Unavailable
from src.stats.conditions import And, PriceVsMA, ValuationPercentile
from src.stats.invalidation import InvalidationRule, InvalidationStatus

logger = get_logger(__name__)

UNQUANTIFIED = "chưa định lượng"

RuleStatus = Literal["triggered", "not_triggered", "unknown", "unquantified"]

# Belief template key -> rule that says the belief no longer holds.
BELIEF_RULES: dict[str, InvalidationRule] = {
    # Exact counterpart of the template's "false" state (trend = below_both).
    "xu_huong_len": InvalidationRule(
        label="Giá Close dưới cả MA50 và MA200",
        condition=And(
            conditions=[PriceVsMA(window=50, side="below"), PriceVsMA(window=200, side="below")]
        ),
    ),
    # Close counterpart of "valuation = expensive": P/E in the top third of its own last
    # 40 published quarters (point-in-time, estimated publication dates).
    "gia_re": InvalidationRule(
        label="P/E thuộc 1/3 cao nhất trong 40 quý gần nhất",
        condition=ValuationPercentile(field="pe", lookback=40, op="gte", threshold=2 / 3),
    ),
}


MAX_RULES = 10  # per thesis: a short list the investor can actually watch


class InvalidRuleError(ValueError):
    """A rule submitted for storage is not a valid quantitative ``InvalidationRule``.

    ``message`` is Vietnamese and safe to show (it names the rule's position, never echoes input).
    """

    def __init__(self, message: str, *, index: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.index = index


def validate_rules(
    rules: Sequence[InvalidationRule | dict[str, Any] | str],
) -> list[InvalidationRule]:
    """Strictly validate rules for storage: every item must be a valid ``InvalidationRule``.

    Free text, invalid JSON, unknown condition types, forecast wording in labels, duplicates
    and more than ``MAX_RULES`` items raise ``InvalidRuleError`` (nothing is dropped silently).
    """
    if len(rules) > MAX_RULES:
        raise InvalidRuleError(f"Tối đa {MAX_RULES} điều kiện cho một thesis.")
    out: list[InvalidationRule] = []
    for i, raw in enumerate(rules):
        rule = parse_rule(raw)
        if rule is None:
            raise InvalidRuleError(
                f"Điều kiện thứ {i + 1} không phải điều kiện định lượng hợp lệ "
                "(cần một Condition của stats.conditions, không nhận văn bản tự do).",
                index=i,
            )
        if rule in out:
            raise InvalidRuleError(f"Điều kiện thứ {i + 1} bị trùng.", index=i)
        out.append(rule)
    return out


def dump_rules(rules: Sequence[InvalidationRule]) -> list[dict[str, Any]] | None:
    """JSON value for ``Thesis.invalidation_rules``; an empty list is stored as NULL."""
    return [r.model_dump(mode="json") for r in rules] or None


def stored_rules(thesis: Any) -> list[dict[str, Any]]:
    """Raw stored rule dicts of ``thesis`` (empty when none or the value is malformed)."""
    raw = getattr(thesis, "invalidation_rules", None)
    if not isinstance(raw, list):
        return []
    return [r for r in raw if isinstance(r, dict)]


class RuleCheck(BaseModel):
    """Result of one invalidation item, quantified or not."""

    model_config = ConfigDict(frozen=True)

    label: str
    source: Literal["assumption", "rule"]
    quantified: bool
    status: RuleStatus
    summary: str
    detail: list[str] = Field(default_factory=list)
    rule: dict[str, Any] | None = None  # InvalidationRule JSON when quantified

    @property
    def triggered(self) -> bool:
        return self.status == "triggered"


def parse_rule(raw: InvalidationRule | dict[str, Any] | str) -> InvalidationRule | None:
    """A rule from a model, a JSON dict or JSON text; None for free text or invalid JSON."""
    if isinstance(raw, InvalidationRule):
        return raw
    payload: Any = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text.startswith("{"):
            return None
        try:
            payload = json.loads(text)
        except ValueError:
            return None
    if not isinstance(payload, dict):
        return None
    try:
        return InvalidationRule.model_validate(payload)
    except (ValidationError, ValueError):
        return None


def unquantified(label: str, source: Literal["assumption", "rule"]) -> RuleCheck:
    return RuleCheck(
        label=label,
        source=source,
        quantified=False,
        status="unquantified",
        summary=f"“{label}”: {UNQUANTIFIED}, hệ thống chưa tự kiểm được bằng số liệu.",
    )


def _label_of(raw: InvalidationRule | dict[str, Any] | str) -> str:
    if isinstance(raw, InvalidationRule):
        return raw.label
    if isinstance(raw, dict):
        return str(raw.get("label") or "Điều kiện không hợp lệ")
    return raw.strip() or "Điều kiện trống"


class InvalidationRuleService:
    """Evaluates invalidation rules of a ticker via ``StatsService.invalidation``."""

    def __init__(self, stats_service: Any) -> None:
        self._stats = stats_service

    async def check_rule(
        self,
        rule: InvalidationRule,
        ticker: str,
        *,
        source: Literal["assumption", "rule"] = "rule",
        label: str | None = None,
        as_of: date | None = None,
    ) -> RuleCheck:
        shown = label or rule.label
        rule_json = rule.model_dump(mode="json")
        try:
            result = await self._stats.invalidation(rule, ticker, as_of=as_of)
        except Exception as exc:  # noqa: BLE001 — one failing rule must not hide the others
            logger.warning(
                "thesis.invalidation_rule_failed", ticker=ticker, error_type=type(exc).__name__
            )
            result = Unavailable(reason="Không tính được điều kiện lúc này.")
        if isinstance(result, Unavailable):
            return RuleCheck(
                label=shown,
                source=source,
                quantified=True,
                status="unknown",
                summary=f"“{rule.label}”: {result.reason}",
                rule=rule_json,
            )
        status: InvalidationStatus = result
        state: RuleStatus = (
            "unknown"
            if not status.defined
            else "triggered"
            if status.triggered
            else "not_triggered"
        )
        return RuleCheck(
            label=shown,
            source=source,
            quantified=True,
            status=state,
            summary=status.plain_summary(),
            detail=status.detail_lines(),
            rule=rule_json,
        )

    async def evaluate(
        self,
        ticker: str,
        rules: Iterable[InvalidationRule | dict[str, Any] | str],
        *,
        as_of: date | None = None,
    ) -> list[RuleCheck]:
        """Explicit rules; free text or invalid JSON comes back "chưa định lượng"."""
        out: list[RuleCheck] = []
        for raw in rules:
            rule = parse_rule(raw)
            if rule is None:
                out.append(unquantified(_label_of(raw), "rule"))
            else:
                out.append(await self.check_rule(rule, ticker, as_of=as_of))
        return out

    async def evaluate_beliefs(
        self,
        ticker: str,
        beliefs: Sequence[tuple[str, str | None]],
        *,
        as_of: date | None = None,
    ) -> list[RuleCheck]:
        """``(text, check_key)`` beliefs of a thesis: mapped templates are evaluated."""
        out: list[RuleCheck] = []
        for text, key in beliefs:
            rule = BELIEF_RULES.get(key or "")
            if rule is None:
                out.append(unquantified(text, "assumption"))
            else:
                out.append(
                    await self.check_rule(
                        rule, ticker, source="assumption", label=text, as_of=as_of
                    )
                )
        return out

    async def evaluate_thesis(
        self,
        thesis: Any,
        extra_rules: Iterable[InvalidationRule | dict[str, Any] | str] = (),
        *,
        as_of: date | None = None,
    ) -> list[RuleCheck]:
        """Rules of ``thesis`` plus caller-supplied rules.

        Stored rules (``Thesis.invalidation_rules``) take precedence: when present they are the
        thesis's invalidation and the belief-template mapping is not used. A stored rule that no
        longer validates (schema drift) comes back "chưa định lượng", never raises. Without
        stored rules, beliefs (assumptions loaded) are mapped through ``BELIEF_RULES``.
        """
        ticker = str(thesis.ticker).upper()
        stored = stored_rules(thesis)
        if stored:
            checks = await self.evaluate(ticker, stored, as_of=as_of)
            checks.extend(await self.evaluate(ticker, extra_rules, as_of=as_of))
            return checks
        beliefs = [
            (str(a.description), getattr(a, "check_key", None))
            for a in (getattr(thesis, "assumptions", None) or [])
        ]
        checks = await self.evaluate_beliefs(ticker, beliefs, as_of=as_of)
        checks.extend(await self.evaluate(ticker, extra_rules, as_of=as_of))
        return checks
