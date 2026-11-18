"""
Schemas for PreTradeAgent.

Owner: ai segment.
Triggered by: manual /pretrade command before placing an order.

Since PR 2E (owner direction 18/11/2026: the app neither forecasts nor gives buy/sell signals)
the agent only explains deterministic statistics: ``PretradeExplanation`` is its output.
``PreTradeCheckOutput`` is no longer produced by the AI; it is kept as the legacy response shape
of ``/api/v1/pretrade/check`` and the Discord embed until those adapters render the Base rate
card (``base_rate_card``) directly.
"""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from src.ai.schemas._base import Verdict, _coerce_confidence


class TradeDecision(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    REDUCE = "REDUCE"
    HOLD = "HOLD"


class AlignmentStatus(StrEnum):
    ALIGNED = "ALIGNED"
    NEUTRAL = "NEUTRAL"
    MISALIGNED = "MISALIGNED"


class ResolutionCategory(StrEnum):
    THESIS_CONFLICT = "THESIS_CONFLICT"
    RISK_LIMIT = "RISK_LIMIT"
    TIMING = "TIMING"
    MARKET_CONDITION = "MARKET_CONDITION"
    PORTFOLIO_BALANCE = "PORTFOLIO_BALANCE"


class ResolutionStep(BaseModel):
    """A single resolution step for a pre-trade conflict."""

    category: ResolutionCategory
    issue: str = Field(description="Specific issue identified")
    resolution: str = Field(description="Recommended resolution")
    priority: Literal["BLOCKING", "HIGH", "MEDIUM", "LOW"] = Field(
        default="MEDIUM",
        description="Priority of resolving this issue before trading",
    )


class PretradeExplanation(BaseModel):
    """Diễn giải số liệu Base rate bằng tiếng Việt đời thường, không dự báo, không khuyến nghị."""

    # PR 2E: plain reading of the Base rate card numbers. The docstring above is the schema
    # description the model sees. No verdict / confidence / proceed field on purpose; callers
    # run ``stats.language`` on every string.

    summary: str = Field(
        min_length=1,
        max_length=600,
        description="Tối đa 2 câu, diễn giải số liệu đã cho (tần suất, n, giai đoạn)",
    )
    points: list[str] = Field(
        default_factory=list,
        description="0-4 ý ngắn, mỗi ý một câu, chỉ dùng số liệu đã cho",
    )

    @field_validator("summary", mode="before")
    @classmethod
    def _strip_summary(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @field_validator("points", mode="before")
    @classmethod
    def _clean_points(cls, v: object) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(p).strip() for p in v if str(p).strip()][:4]


class PreTradeCheckOutput(BaseModel):
    """Legacy /pretrade response shape (api v1 + Discord embed), no longer an AI output.

    Owner: ai segment. Built by ``thesis.PreTradeService.check`` from the Base rate card:
    ``verdict`` is always NEUTRAL, ``confidence`` 0 and ``proceed_recommendation`` only says
    whether a deterministic risk check blocks the order. ``base_rate_card`` carries the full
    card (JSON) for adapters that already render it.
    """

    ticker: str
    intended_action: TradeDecision
    alignment: AlignmentStatus = Field(
        description="How well the trade aligns with existing thesis and strategy"
    )
    verdict: Verdict
    confidence: float = Field(ge=0.0, le=1.0)
    proceed_recommendation: bool = Field(
        description="True if AI recommends proceeding with the trade"
    )
    blocking_issues: list[str] = Field(
        default_factory=list,
        description="Issues that must be resolved before trading",
    )
    resolution_steps: list[ResolutionStep] = Field(
        default_factory=list,
        description="Ordered steps to resolve conflicts",
    )
    risk_summary: str = Field(description="Brief risk assessment for this specific trade")
    thesis_alignment_note: str = Field(
        default="",
        description="How this trade relates to the existing thesis",
    )
    sizing_note: str = Field(
        default="",
        description="Position sizing guidance if applicable",
    )
    confidence_explanation: str = Field(
        default="",
        description="Why confidence is at this level",
    )
    summary: str = Field(description="2-3 sentence overall summary")
    base_rate_card: dict[str, Any] | None = Field(
        default=None,
        description="Base rate card (thesis.pretrade_card.BaseRateCard as JSON), PR 2E",
    )

    @field_validator("confidence", mode="before")
    @classmethod
    def coerce_conf(cls, v: object) -> float:
        return _coerce_confidence(v)

    @field_validator("blocking_issues", "resolution_steps", mode="before")
    @classmethod
    def ensure_lists(cls, v: object) -> list[object]:
        if not isinstance(v, list):
            return []
        return v
