"""Base rate card: the /pretrade answer since PR 2E (no verdict, no buy/sell signal).

Owner: thesis segment.

A card is deterministic statistics from ``market.StatsService`` (base rate of the ticker's
current state, drawdown, liquidity with sessions to exit the intended quantity, volatility
regime), the deterministic risk checks of the pre-trade flow and an explanation: the AI's
plain-Vietnamese reading of those numbers when it passed ``stats.language``, else a fallback
built from the engine's own summaries.

``to_legacy_output`` maps the card onto the old ``PreTradeCheckOutput`` so the api v1 route and
the Discord embed keep working until they render the card (``base_rate_card``) themselves.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.ai.schemas import AlignmentStatus, PreTradeCheckOutput, TradeDecision, Verdict
from src.stats.common import Unavailable
from src.stats.report import ConditionalReturns, HorizonStats
from src.thesis.invalidation_rules import RuleCheck
from src.thesis.models import CARD_ADVICE_SIGNAL

CARD_MARKER = CARD_ADVICE_SIGNAL  # DecisionLog.active_signal of a card advice (not a verdict)

StatKind = Literal["baserate", "drawdown", "liquidity", "vol_regime"]
RiskLevel = Literal["block", "warn", "info"]


class StatSection(BaseModel):
    """One statistic: two-layer wording (summary, detail) plus the key numbers."""

    model_config = ConfigDict(frozen=True)

    kind: StatKind
    available: bool
    summary: str = ""
    detail: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reason: str | None = None  # why it is unavailable (Vietnamese)
    data: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def unavailable(cls, kind: StatKind, reason: str) -> StatSection:
        return cls(kind=kind, available=False, reason=reason)

    @classmethod
    def from_report(
        cls, kind: StatKind, report: Any, data: dict[str, Any] | None = None
    ) -> StatSection:
        """Section from a ``src.stats`` report (or ``Unavailable``)."""
        if isinstance(report, Unavailable):
            return cls.unavailable(kind, report.reason)
        return cls(
            kind=kind,
            available=True,
            summary=report.plain_summary(),
            detail=list(report.detail_lines()),
            warnings=list(report.warnings()),
            data=data or {},
        )


def horizon_data(h: HorizonStats) -> dict[str, Any]:
    """Numbers of one base-rate horizon: n, period, hit rate, P10/P50/P90, baseline."""
    return {
        "horizon": h.horizon,
        "label": h.label,
        "n_episodes": h.n_episodes,
        "hits": h.hits,
        "hit_rate": h.hit_rate,
        "p10": h.p10,
        "p50": h.p50,
        "p90": h.p90,
        "baseline_n": h.baseline.n,
        "baseline_hit_rate": h.baseline.hit_rate,
        "baseline_p50": h.baseline.p50,
        "small_sample": h.small_sample,
        "period_start": h.period_start.isoformat() if h.period_start else None,
        "period_end": h.period_end.isoformat() if h.period_end else None,
    }


def baserate_data(report: ConditionalReturns) -> dict[str, Any]:
    return {
        "condition": report.condition_label,
        "horizons": [horizon_data(h) for h in report.horizons],
    }


class RiskCheck(BaseModel):
    """A deterministic rule of the pre-trade flow (not an opinion)."""

    model_config = ConfigDict(frozen=True)

    code: str
    level: RiskLevel
    message: str


class Explanation(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: Literal["ai", "fallback"]
    summary: str
    points: list[str] = Field(default_factory=list)


class BaseRateCard(BaseModel):
    """The /pretrade answer: numbers first, no verdict, no recommendation."""

    ticker: str
    intended_action: TradeDecision
    quantity: int | None = None
    price: float | None = None
    as_of: date | None = None
    state_label: str | None = None  # the "current state" the base rate is computed for
    summary: str  # deterministic, at most two sentences (engine wording)
    stats: dict[str, StatSection]
    risk_checks: list[RiskCheck] = Field(default_factory=list)
    invalidation: list[RuleCheck] = Field(default_factory=list)
    sizing_note: str = ""
    explanation: Explanation

    @property
    def blocking(self) -> list[RiskCheck]:
        return [r for r in self.risk_checks if r.level == "block"]

    def facts_for_ai(self) -> dict[str, Any]:
        """Plain data handed to the explainer (no domain objects, no explanation)."""
        sections = {
            k: (
                {"summary": s.summary, "detail": s.detail, "warnings": s.warnings, **s.data}
                if s.available
                else {"chưa_có_dữ_liệu": s.reason}
            )
            for k, s in self.stats.items()
        }
        return {
            "ticker": self.ticker,
            "intended_action": str(self.intended_action),
            "quantity": self.quantity,
            "state": self.state_label,
            **sections,
            "risk_checks": [r.message for r in self.risk_checks],
            "invalidation": [c.summary for c in self.invalidation],
        }

    def rationale(self) -> str:
        """Human text for the DecisionLog row (no JSON)."""
        lines = [f"Base rate card · {self.intended_action} {self.ticker}", self.summary]
        base = self.stats.get("baserate")
        if base is not None and base.available:
            lines.extend(base.detail[:3])
        lines.extend(f"[{r.level}] {r.message}" for r in self.risk_checks[:5])
        return "\n".join(line for line in lines if line)

    def to_legacy_output(self) -> PreTradeCheckOutput:
        """Old /pretrade shape for adapters not yet migrated (api v1, Discord embed).

        ``verdict`` NEUTRAL and ``confidence`` 0 are placeholders, not an opinion;
        ``proceed_recommendation`` is False only when a deterministic risk check blocks.
        """
        blocking = [r.message for r in self.blocking]
        warns = [r.message for r in self.risk_checks if r.level == "warn"]
        risk_summary = " ".join([*warns, *blocking]) or self.summary
        thesis_note = " ".join(c.summary for c in self.invalidation)
        return PreTradeCheckOutput(
            ticker=self.ticker,
            intended_action=self.intended_action,
            alignment=AlignmentStatus.NEUTRAL,
            verdict=Verdict.NEUTRAL,
            confidence=0.0,
            proceed_recommendation=not blocking,
            blocking_issues=blocking,
            resolution_steps=[],
            risk_summary=risk_summary,
            thesis_alignment_note=thesis_note,
            sizing_note=self.sizing_note,
            confidence_explanation=(
                "Không có độ tin cậy dự báo: Base rate là thống kê lịch sử, xem số lần (n) và "
                "giai đoạn trong base_rate_card."
            ),
            summary=self.explanation.summary,
            base_rate_card=self.model_dump(mode="json"),
        )


def fallback_explanation(stats: dict[str, StatSection], summary: str) -> Explanation:
    """Deterministic explanation: the engine's own (already validated) summaries."""
    points = [s.summary for k, s in stats.items() if k != "baserate" and s.available and s.summary]
    return Explanation(source="fallback", summary=summary, points=points)
