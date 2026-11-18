"""Response DTO of POST /api/v1/pretrade/check: the Base rate card (no verdict, no signal).

The app never forecasts and never says buy or sell. Every free-text string is checked again
with ``stats.language.check_plain_language`` so wording that slipped past the service cannot
reach the client (a violation is a server bug: the route answers 503 with a hidden reason).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.stats.language import check_plain_language

STAT_KINDS = ("baserate", "drawdown", "liquidity", "vol_regime")


def _plain(value: str) -> str:
    return check_plain_language(value)


def _plain_all(values: list[str]) -> list[str]:
    return [check_plain_language(v) for v in values]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatOut(_Out):
    kind: str = ""
    summary: str = ""
    detail: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    available: bool
    reason: str | None = None  # why the statistic is unavailable (Vietnamese)
    data: dict[str, Any] = Field(default_factory=dict)  # numbers: n, P10/P50/P90, baseline…

    _summary = field_validator("summary")(_plain)
    _lists = field_validator("detail", "warnings")(_plain_all)


class StatsOut(_Out):
    baserate: StatOut
    drawdown: StatOut
    liquidity: StatOut
    vol_regime: StatOut


class RiskCheckOut(_Out):
    code: str
    level: Literal["block", "warn", "info"]
    message: str

    _message = field_validator("message")(_plain)


class InvalidationOut(_Out):
    label: str
    source: Literal["assumption", "rule"]
    quantified: bool
    status: Literal["triggered", "not_triggered", "unknown", "unquantified"]
    summary: str
    detail: list[str] = Field(default_factory=list)

    _summary = field_validator("summary")(_plain)


class ExplanationOut(_Out):
    source: Literal["ai", "fallback"]
    summary: str
    points: list[str] = Field(default_factory=list)

    _summary = field_validator("summary")(_plain)
    _points = field_validator("points")(_plain_all)


class PreTradeCardResponse(_Out):
    """Statistics of the intended order, deterministic risk checks and an explanation."""

    ticker: str
    intended_action: Literal["BUY", "SELL", "REDUCE", "HOLD"]
    quantity: int | None
    summary: str
    stats: StatsOut
    risk_checks: list[RiskCheckOut]
    invalidation: list[InvalidationOut]
    sizing_note: str
    explanation: ExplanationOut
    advice_id: int | None  # PRETRADE_ADVICE row, sent back with the order that follows

    _summary = field_validator("summary", "sizing_note")(_plain)

    @classmethod
    def from_card(cls, card: Any, advice_id: int | None) -> PreTradeCardResponse:
        """Map a ``thesis.pretrade_card.BaseRateCard``; raises ``ValueError`` on bad wording."""

        def stat(kind: str) -> dict[str, Any]:
            s = card.stats.get(kind)
            if s is None:
                return {"kind": kind, "available": False, "reason": "Chưa có dữ liệu."}
            return {
                "kind": kind,
                "data": dict(getattr(s, "data", None) or {}),
                "summary": s.summary,
                "detail": list(s.detail),
                "warnings": list(s.warnings),
                "available": s.available,
                "reason": s.reason,
            }

        return cls.model_validate(
            {
                "ticker": card.ticker,
                "intended_action": str(card.intended_action),
                "quantity": card.quantity,
                "summary": card.summary,
                "stats": {k: stat(k) for k in STAT_KINDS},
                "risk_checks": [r.model_dump() for r in card.risk_checks],
                "invalidation": [c.model_dump(exclude={"rule"}) for c in card.invalidation],
                "sizing_note": card.sizing_note,
                "explanation": card.explanation.model_dump(),
                "advice_id": advice_id,
            }
        )
