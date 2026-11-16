"""Decision & Lesson API routes.

Owner: api segment.
Exposes DecisionService and LessonService capabilities over HTTP.

Route group: /api/v1/decisions  and  /api/v1/lessons

Endpoints:
    POST   /decisions/              — log a new trade decision
    GET    /decisions/              — list decisions (optional ?evaluated_only=true)
    POST   /decisions/{id}/evaluate — evaluate realized outcome (no AI)
    POST   /decisions/{id}/replay   — run AI replay analysis (persists the lesson)
    GET    /lessons/                — list lesson snippets (optional ?ticker=VCB)

All routes are scoped to the authenticated owner via get_current_user_id.
No business logic here — thin adapter delegating to domain services.

Contract notes:
- POST /decisions requires thesis_id (NOT NULL FK on DecisionLog).
  ticker is derived from the linked thesis automatically.
  execution_price overrides quote_service price when provided.
- GET /decisions delegates filtering to DecisionService.list_decisions().
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import (
    get_current_user_id,
    get_db,
    get_decision_service,
    get_lesson_service,
)
from src.api.dto.common import (
    MAX_QTY,
    MAX_STOCK_PRICE,
    OptionalTickerQuery,
    Ticker,
    V1RequestModel,
)
from src.api.errors import hide_exc
from src.readmodel.cache_subscriber import invalidate_after_commit

router = APIRouter(tags=["decisions"])


# ---------------------------------------------------------------------------
# Request / Response DTOs
# ---------------------------------------------------------------------------


class LogDecisionRequest(V1RequestModel):
    """Request body for POST /decisions.

    thesis_id optional (P2a): khi có, ticker lấy từ thesis; khi không, phải gửi ticker.
    execution_price: actual fill price ("Giá thực hiện"); if omitted, live quote is used.
    quantity: number of shares traded ("Khối lượng"); optional, stored for context.
    """

    thesis_id: int | None = Field(None, description="ID of the linked Thesis (optional)")
    ticker: Ticker | None = Field(None, description="Bắt buộc khi không có thesis_id")
    decision_type: str = Field(..., max_length=16, description="BUY | SELL | HOLD | ADD | REDUCE")
    advice_id: int | None = Field(
        None,
        description="P2b: id lời khuyên pretrade (PRETRADE_ADVICE) đã xem trước khi quyết định",
    )
    rationale: str = Field(..., min_length=1, max_length=2000)
    execution_price: float | None = Field(
        None,
        gt=0,
        le=MAX_STOCK_PRICE,
        description="Actual fill price (Giá thực hiện). Overrides live quote when provided.",
    )
    quantity: int | None = Field(
        None,
        gt=0,
        le=MAX_QTY,
        description="Number of shares traded (Khối lượng).",
    )
    brief_summary: str | None = Field(None, max_length=500)
    active_signal: str | None = Field(None, max_length=100)
    review_horizon_days: int = Field(30, ge=1, le=365)


class DecisionResponse(BaseModel):
    id: int
    user_id: str
    thesis_id: int | None
    ticker: str
    decision_type: str
    price_at_decision: float | None
    quantity: int | None
    advice_id: int | None = None
    adherence: str | None = None
    thesis_score_at_decision: float | None
    rationale: str
    review_horizon_days: int
    outcome_pnl_pct: float | None
    outcome_verdict: str | None
    key_lesson: str | None
    pattern_detected: str | None
    decision_at: str
    outcome_evaluated_at: str | None

    @classmethod
    def from_orm(cls, d: object) -> DecisionResponse:
        return cls(
            id=d.id,  # type: ignore[attr-defined]
            user_id=d.user_id,  # type: ignore[attr-defined]
            thesis_id=d.thesis_id,  # type: ignore[attr-defined]
            ticker=d.ticker,  # type: ignore[attr-defined]
            decision_type=str(d.decision_type),  # type: ignore[attr-defined]
            price_at_decision=d.price_at_decision,  # type: ignore[attr-defined]
            quantity=getattr(d, "quantity", None),
            advice_id=getattr(d, "advice_id", None),
            adherence=getattr(d, "adherence", None),
            thesis_score_at_decision=d.thesis_score_at_decision,  # type: ignore[attr-defined]
            rationale=d.rationale,  # type: ignore[attr-defined]
            review_horizon_days=d.review_horizon_days,  # type: ignore[attr-defined]
            outcome_pnl_pct=d.outcome_pnl_pct,  # type: ignore[attr-defined]
            outcome_verdict=str(d.outcome_verdict) if d.outcome_verdict is not None else None,  # type: ignore[attr-defined]
            key_lesson=d.key_lesson,  # type: ignore[attr-defined]
            pattern_detected=d.pattern_detected,  # type: ignore[attr-defined]
            decision_at=d.decision_at.isoformat(),  # type: ignore[attr-defined]
            outcome_evaluated_at=(
                d.outcome_evaluated_at.isoformat()  # type: ignore[attr-defined]
                if d.outcome_evaluated_at  # type: ignore[attr-defined]
                else None
            ),
        )


class ReplayResponse(BaseModel):
    decision_id: int
    outcome_verdict: str | None
    outcome_pnl_pct: float | None
    what_went_right: list[str]
    what_went_wrong: list[str]
    key_lesson: str | None
    pattern_detected: str | None
    suggested_adjustment: str | None
    confidence: float


class LessonSnippetResponse(BaseModel):
    decision_id: int
    ticker: str
    decision_type: str
    outcome_verdict: str | None
    key_lesson: str
    pattern_detected: str | None
    decision_at: str


# ---------------------------------------------------------------------------
# Decision endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/decisions",
    response_model=DecisionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Log a new trade decision",
)
async def log_decision(
    body: LogDecisionRequest,
    user_id: Annotated[str, Depends(get_current_user_id)],
    svc: Any = Depends(get_decision_service),
    session: AsyncSession = Depends(get_db),
) -> DecisionResponse:
    """Log a trade decision for future outcome evaluation and replay.

    execution_price (Giá thực hiện) overrides live quote when provided.
    quantity (Khối lượng) is stored as context for the trade.
    """
    try:
        decision = await svc.log_decision(
            user_id=user_id,
            thesis_id=body.thesis_id,
            ticker=body.ticker,
            advice_id=body.advice_id,
            decision_type=body.decision_type.upper().strip(),
            rationale=body.rationale,
            execution_price=body.execution_price,
            quantity=body.quantity,
            brief_summary=body.brief_summary,
            active_signal=body.active_signal,
            review_horizon_days=body.review_horizon_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=hide_exc(exc, "Lỗi máy chủ, thử lại sau."),
        ) from exc
    invalidate_after_commit(session, user_id)
    return DecisionResponse.from_orm(decision)


@router.get(
    "/decisions",
    response_model=list[DecisionResponse],
    summary="List trade decisions",
)
async def list_decisions(
    user_id: Annotated[str, Depends(get_current_user_id)],
    evaluated_only: bool = Query(False, description="Return only evaluated decisions"),
    ticker: OptionalTickerQuery = None,
    limit: int = Query(50, ge=1, le=200),
    svc: Any = Depends(get_decision_service),
) -> list[DecisionResponse]:
    """List trade decisions for the current user."""
    decisions = await svc.list_decisions(
        user_id,
        evaluated_only=evaluated_only,
        ticker=ticker.upper().strip() if ticker else None,
        limit=limit,
    )
    return [DecisionResponse.from_orm(d) for d in decisions]


@router.post(
    "/decisions/{decision_id}/evaluate",
    response_model=DecisionResponse,
    summary="Evaluate realized outcome for a decision",
)
async def evaluate_decision(
    decision_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
    svc: Any = Depends(get_decision_service),
    session: AsyncSession = Depends(get_db),
) -> DecisionResponse:
    """Compute realized PnL and assign CORRECT/INCORRECT/MIXED verdict.
    No AI call — pure price comparison.
    """
    from src.thesis.decision_service import DecisionNotFoundError  # noqa: PLC0415

    try:
        decision = await svc.evaluate_outcome(decision_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy quyết định."
        ) from exc
    except ValueError as exc:
        # Domain refusal (no price yet / type not scorable): 422 with a Vietnamese message,
        # never the internal English text.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=hide_exc(
                exc, "Quyết định này chưa chấm được: chưa có giá hoặc loại lệnh không chấm kết quả."
            ),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=hide_exc(exc, "Lỗi máy chủ, thử lại sau."),
        ) from exc
    invalidate_after_commit(session, user_id)
    return DecisionResponse.from_orm(decision)


@router.post(
    "/decisions/{decision_id}/replay",
    response_model=ReplayResponse,
    summary="Run AI replay analysis for a decision",
)
async def replay_decision(
    decision_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
    svc: Any = Depends(get_decision_service),
    session: AsyncSession = Depends(get_db),
) -> ReplayResponse:
    """Run ReplayAgent on an evaluated decision to extract key_lesson and pattern.
    Persists lesson back to DecisionLog automatically.
    """
    from src.ai.client import AIError  # noqa: PLC0415
    from src.thesis.decision_service import DecisionNotFoundError  # noqa: PLC0415

    try:
        envelope = await svc.replay_decision(decision_id, user_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy quyết định."
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=hide_exc(exc, "Cần chấm kết quả quyết định trước khi rút bài học."),
        ) from exc
    except AIError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=hide_exc(exc, "AI tạm thời không trả lời, thử lại sau."),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=hide_exc(exc, "Lỗi máy chủ, thử lại sau."),
        ) from exc

    invalidate_after_commit(session, user_id)
    r = envelope.replay
    d_id = envelope.decision_id
    rows = await svc.list_decisions(user_id, limit=200)
    matched = next((row for row in rows if row.id == d_id), None)

    return ReplayResponse(
        decision_id=d_id,
        outcome_verdict=envelope.outcome_verdict,
        outcome_pnl_pct=matched.outcome_pnl_pct if matched else None,
        what_went_right=getattr(r, "what_went_right", []) or [],
        what_went_wrong=getattr(r, "what_went_wrong", []) or [],
        key_lesson=getattr(r, "key_lesson", None),
        pattern_detected=getattr(r, "pattern_detected", None),
        suggested_adjustment=getattr(r, "suggested_adjustment", None),
        confidence=getattr(r, "confidence", 0.0) or 0.0,
    )


# ---------------------------------------------------------------------------
# Lesson endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/lessons",
    response_model=list[LessonSnippetResponse],
    summary="List persisted AI lessons",
)
async def list_lessons(
    user_id: Annotated[str, Depends(get_current_user_id)],
    ticker: OptionalTickerQuery = None,
    limit: int = Query(10, ge=1, le=50),
    lookback_days: int = Query(90, ge=1, le=365),
    lesson_svc: Any = Depends(get_lesson_service),
) -> list[LessonSnippetResponse]:
    """Return recent AI lessons from the Decision Replay loop."""
    snippets = await lesson_svc.get_recent_lessons(
        user_id,
        ticker=ticker.upper().strip() if ticker else None,
        max_lessons=limit,
        lookback_days=lookback_days,
    )
    return [
        LessonSnippetResponse(
            decision_id=s.decision_id,
            ticker=s.ticker,
            decision_type=s.decision_type,
            outcome_verdict=s.outcome_verdict,
            key_lesson=s.key_lesson,
            pattern_detected=s.pattern_detected,
            decision_at=s.decision_at,
        )
        for s in snippets
    ]
