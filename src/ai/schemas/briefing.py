"""
Schemas for BriefingAgent (morning and EOD briefs).

Owner: ai segment.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.ai.schemas._base import Verdict, _coerce_confidence
from src.ai.schemas.portfolio_risk import PortfolioRiskNarrativeOutput


class MarketSentiment(StrEnum):
    """Market sentiment values used by BriefingAgent.

    Canonical values (AI prompt instructs these): RISK_ON, RISK_OFF, MIXED, UNCERTAIN.
    Legacy values (kept for backward compat with old BriefSnapshot DB records): BULLISH, BEARISH, NEUTRAL.
    """

    RISK_ON = "RISK_ON"
    RISK_OFF = "RISK_OFF"
    MIXED = "MIXED"
    UNCERTAIN = "UNCERTAIN"
    # Legacy — kept for backward compat; do not use in new prompts
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class ActionPriority(StrEnum):
    ACT_TODAY = "ACT_TODAY"
    WATCH_MORE = "WATCH_MORE"
    SKIP_TODAY = "SKIP_TODAY"


class PrioritizedAction(BaseModel):
    """A single prioritized action item in a brief."""

    ticker: str = Field(default="", description="Ticker symbol if applicable")
    priority: ActionPriority
    action: str = Field(description="Short action description")
    rationale: str = Field(description="Why this action at this priority")
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    urgency: Literal["now", "today", "this_week"] = Field(
        default="today",
        description=(
            "Mức độ khẩn: "
            "now=trong phiên này (ATC/trước 2h), "
            "today=trước EOD, "
            "this_week=3-5 ngày tới. "
            "ACT_TODAY phải là 'now' hoặc 'today'."
        ),
    )
    invalidation_trigger: str = Field(
        default="",
        description=(
            "Điều gì sẽ làm action này sai — bắt buộc với ACT_TODAY. "
            "VD: 'VNM đóng cửa trên 85,000', 'volume < 500k', 'VN-Index phá 1,250'."
        ),
    )

    @property
    def reason(self) -> str:
        return self.rationale

    @model_validator(mode="before")
    @classmethod
    def coerce_reason_to_rationale(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if data.get("ticker") is None:
            data = dict(data)
            data["ticker"] = ""
        if "rationale" not in data or not data.get("rationale"):
            for alias in ("reason", "explanation", "why"):
                if data.get(alias):
                    data = dict(data)
                    data["rationale"] = data[alias]
                    break
        return data

    @field_validator("confidence", mode="before")
    @classmethod
    def coerce_conf(cls, v: object) -> float:
        return _coerce_confidence(v)


class ActionQueue(BaseModel):
    """Derived action queue from BriefOutput.prioritized_actions.

    Populated by build_action_queue model_validator in BriefOutput.
    Not filled directly by AI.
    """

    queue: list[PrioritizedAction] = Field(
        default_factory=list,
        description=(
            "Sorted actions: ACT_TODAY (now first) -> WATCH_MORE -> SKIP_TODAY. "
            "Max 5. Tiebreak by urgency then confidence descending."
        ),
    )
    top_action: PrioritizedAction | None = Field(
        default=None,
        description="ACT_TODAY item with highest urgency+confidence; None if no ACT_TODAY.",
    )
    signal_summary: str = Field(
        default="",
        description=(
            "Summary string: '🔴 <urgent tickers>  🟡 <watch tickers>'. "
            "Fallback: '🟢 no urgent actions'."
        ),
    )


class WatchlistTickerSummary(BaseModel):
    """Per-ticker summary in a brief."""

    ticker: str
    price: float = Field(default=0.0, description="Current price")
    change_pct: float = Field(default=0.0, description="Price change % today")
    signal: str = Field(default="neutral", description="bullish | bearish | neutral")
    one_line: str = Field(description="One-sentence summary for this ticker")
    watch_reason: str = Field(default="", description="Why this is on watchlist")
    verdict: Verdict = Verdict.NEUTRAL
    one_liner: str = Field(default="", description="Alias for one_line (legacy)")
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)

    @field_validator("confidence", mode="before")
    @classmethod
    def coerce_conf(cls, v: object) -> float:
        return _coerce_confidence(v)


class PortfolioPositionBrief(BaseModel):
    """Brief summary of a single portfolio position."""

    ticker: str
    pnl_pct: float | None = None
    verdict: Verdict = Verdict.NEUTRAL
    note: str = Field(default="", description="Short portfolio-level observation")


class BriefExtremesExplanation(BaseModel):
    """Đọc lại các chỉ số cực đoan đã tính bằng tiếng Việt đời thường, không dự báo."""

    # PR 2F: the model only re-reads numbers computed by the stats engine. The docstring
    # above is the schema description the model sees. No sentiment / verdict / action field
    # on purpose; callers run ``stats.language`` on every string.

    headline: str = Field(
        min_length=1,
        max_length=200,
        description="Một câu ngắn (tối đa 15 từ) nêu điều nổi bật nhất trong số liệu đã cho",
    )
    summary: str = Field(
        min_length=1,
        max_length=600,
        description="Tối đa 2 câu, diễn giải số liệu đã cho theo tần suất, kèm n và giai đoạn",
    )

    @field_validator("headline", "summary", mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v


class BriefOutput(BaseModel):
    """A stored/rendered brief (morning or EOD).

    PR 2F: ``BriefingService`` builds it from the statistics engine. ``extremes`` holds the
    deterministic lines (metrics at <= P5 or >= P95 of their own history, with n and the
    data period); ``headline`` / ``summary`` are the AI reading of those lines when it
    passed the plain-language check (``summary_source="ai"``), else deterministic text.

    The verdict-era fields (``sentiment``, ``prioritized_actions``, ``ticker_summaries``,
    ``portfolio_summary``...) stay so old snapshots still parse and the API shape does not
    change, but new briefs leave them at their defaults and the formatter does not render
    them.
    """

    headline: str = Field(description="One-sentence headline")
    sentiment: MarketSentiment = Field(
        default=MarketSentiment.UNCERTAIN,
        description="[LEGACY] Not set or rendered since PR 2F (no market lean).",
    )
    summary: str = Field(default="", description="At most 2 sentences")
    extremes: list[str] = Field(
        default_factory=list,
        description="Deterministic lines: metrics at <= P5 / >= P95 of their own history",
    )
    summary_source: Literal["ai", "rules"] = Field(
        default="rules",
        description="'ai' when headline/summary come from the AI reading, else 'rules'",
    )
    key_movers: list[str] = Field(default_factory=list, description="Notable tickers or sectors")
    watchlist_alerts: list[str] = Field(
        default_factory=list,
        description="Watchlist-specific observations",
    )
    action_items: list[str] = Field(
        default_factory=list,
        description="[DEPRECATED] Flat action list. Superseded by prioritized_actions.",
    )
    prioritized_actions: list[PrioritizedAction] = Field(
        default_factory=list,
        description=(
            "Hành động phân loại theo priority: ACT_TODAY -> WATCH_MORE -> SKIP_TODAY. "
            "AI phải xuất ít nhất 1 item khi có watchlist. "
            "Formatter nhóm theo bucket và render thành 3 section Discord."
        ),
    )
    ticker_summaries: list[WatchlistTickerSummary] = Field(
        default_factory=list,
        description="Per-ticker summary for each watchlist item",
    )
    portfolio_summary: list[str] = Field(
        default_factory=list,
        description=(
            "[LEGACY] Nhận xét portfolio alignment flat list. "
            "Superseded by portfolio_narrative. Retained for backward compat."
        ),
    )
    portfolio_narrative: PortfolioRiskNarrativeOutput | None = Field(
        default=None,
        description=(
            "Structured portfolio risk narrative from PortfolioRiskNarratorAgent. "
            "None khi không có portfolio data hoặc agent chưa chạy. "
            "Downstream: bot /brief render opening_line + chapters; "
            "readmodel cache risk_score cho portfolio risk timeline."
        ),
    )
    trend_predictions: list[Any] | None = Field(
        default=None,
        description=(
            "Precomputed TrendPrediction list từ TrendPredictionStore. "
            "None khi store chưa được inject hoặc tickers rỗng. "
            "Mỗi item có: symbol, verdict, direction, confidence, horizon, "
            "risk_signals, next_watch, reasoning. "
            "Downstream: bot render /brief trend section; "
            "readmodel cache verdict distribution cho dashboard."
        ),
    )
    action_queue: ActionQueue = Field(
        default_factory=ActionQueue,
        description=(
            "Derived từ prioritized_actions — không do AI điền trực tiếp. "
            "Populated bởi build_action_queue model_validator. "
            "Downstream (bot, formatter, readmodel) dùng field này thay vì "
            "tự sort/filter prioritized_actions."
        ),
    )

    @field_validator("prioritized_actions", mode="before")
    @classmethod
    def ensure_prioritized_list(cls, v: object) -> list[object]:
        if not isinstance(v, list):
            return []
        return v

    @model_validator(mode="after")
    def build_action_queue(self) -> BriefOutput:
        """Derive ActionQueue từ prioritized_actions sau khi AI parse xong."""
        actions = self.prioritized_actions
        if not actions:
            return self

        _priority_order = {
            ActionPriority.ACT_TODAY: 0,
            ActionPriority.WATCH_MORE: 1,
            ActionPriority.SKIP_TODAY: 2,
        }
        # Secondary sort: urgency weight within same priority bucket
        _urgency_order = {"now": 0, "today": 1, "this_week": 2}
        sorted_actions = sorted(
            actions,
            key=lambda a: (
                _priority_order.get(a.priority, 9),
                _urgency_order.get(a.urgency, 9),
                -a.confidence,
            ),
        )
        queue = sorted_actions[:5]

        top_action = next((a for a in queue if a.priority == ActionPriority.ACT_TODAY), None)

        urgent = [a.ticker for a in queue if a.priority == ActionPriority.ACT_TODAY and a.ticker]
        watch = [a.ticker for a in queue if a.priority == ActionPriority.WATCH_MORE and a.ticker]
        if urgent or watch:
            urgent_str = " ".join(urgent) if urgent else ""
            watch_str = " ".join(watch) if watch else ""
            parts = []
            if urgent_str:
                parts.append(f"\U0001f534 {urgent_str}")
            if watch_str:
                parts.append(f"\U0001f7e1 {watch_str}")
            signal_summary = "  ".join(parts) if parts else "\U0001f7e2 no urgent actions"
        else:
            act_count = sum(1 for a in queue if a.priority == ActionPriority.ACT_TODAY)
            watch_count = sum(1 for a in queue if a.priority == ActionPriority.WATCH_MORE)
            signal_summary = f"\U0001f534 {act_count} urgent  \U0001f7e1 {watch_count} watch"

        self.action_queue = ActionQueue(
            queue=queue,
            top_action=top_action,
            signal_summary=signal_summary,
        )
        return self
