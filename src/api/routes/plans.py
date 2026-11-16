"""Plans routes — "Kế hoạch nắm giữ" (cách đọc thesis cho người không làm tài chính).

Owner: api segment (adapter mỏng). Logic ở thesis.plan / thesis.plan_service.

Endpoints:
    GET  /plans/templates  — mẫu "điều tôi tin" hệ thống tự kiểm được bằng số liệu
    GET  /plans/suggest    — gợi ý cho 1 mã: điều nào đang đúng, Stop-loss / Target
    GET  /plans            — kế hoạch đang mở: đèn, lý do, tóm tắt, điều tôi tin, sự kiện
    POST /plans            — tạo kế hoạch (4 câu hỏi)
    POST /plans/check      — kiểm tra ngay (ghi kết quả; bình thường chạy tự động sau đóng cửa)
    POST /plans/{id}/explain — AI giải thích bằng lời các số liệu đã tính (chỉ khi người dùng bấm)
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import (
    get_ai_client,
    get_baserate_service,
    get_current_user_id,
    get_db,
    get_quote_service,
)
from src.api.dto.common import MAX_STOCK_PRICE, Ticker, TickerQuery, V1RequestModel
from src.api.errors import hide_exc
from src.market.baserate import FEATURE_LABELS
from src.market.ohlcv_service import _today_ict
from src.thesis.plan import BELIEF_TEMPLATES
from src.thesis.plan_service import (
    InvalidPlanLevelsError,
    NewBelief,
    NewEvent,
    PlanCheckService,
    PlanSourceUnavailableError,
    UnknownTickerError,
    create_plan,
    plan_view,
    require_known_ticker,
    suggest_for_ticker,
)

router = APIRouter(prefix="/plans", tags=["plans"])


class BeliefIn(V1RequestModel):
    text: str = Field(default="", max_length=500)
    check_key: str | None = Field(default=None, max_length=32)


class EventIn(V1RequestModel):
    text: str = Field(..., min_length=1, max_length=500)
    expected_date: date | None = None


class PlanCreate(V1RequestModel):
    ticker: Ticker
    title: str = Field(default="", max_length=255)
    entry_price: float | None = Field(default=None, gt=0, le=MAX_STOCK_PRICE)
    stop_price: float | None = Field(default=None, gt=0, le=MAX_STOCK_PRICE)
    target_price: float | None = Field(default=None, gt=0, le=MAX_STOCK_PRICE)
    review_by: date | None = None
    beliefs: list[BeliefIn] = Field(default_factory=list, max_length=10)
    events: list[EventIn] = Field(default_factory=list, max_length=10)
    note: str | None = Field(default=None, max_length=2000)


def _state_provider(baserate_svc: Any) -> Any:
    async def provider(ticker: str) -> dict[str, str] | None:
        rep = await baserate_svc.analyze(ticker)
        return dict(rep.state) or None

    return provider


@router.get("/templates")
async def get_templates() -> list[dict[str, str]]:
    return [
        {"key": t.key, "label": t.label, "explain": t.explain} for t in BELIEF_TEMPLATES.values()
    ]


@router.get("/suggest")
async def suggest(
    ticker: TickerQuery,
    entry: float | None = Query(default=None, gt=0, le=MAX_STOCK_PRICE),
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
) -> dict[str, Any]:
    """Gợi ý khi tạo kế hoạch: điều nào hiện đang đúng với mã + mức gợi ý từ tiền lệ."""
    try:
        sug = await suggest_for_ticker(
            ticker,
            entry,
            quote_service=quote_svc,
            baserate_service=baserate_svc,
            today=_today_ict(),
        )
    except UnknownTickerError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PlanSourceUnavailableError as exc:
        what = "giá" if exc.source == "quote" else "tiền lệ"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc.__cause__ or exc, f"Không lấy được {what} {exc.ticker}"),
        ) from exc
    lv = sug.levels
    return {
        "ticker": sug.ticker,
        "entry_price": sug.entry_price,
        "stop_price": lv.stop_price,
        "stop_note": lv.stop_note,
        "target_price": lv.target_price,
        "target_note": lv.target_note,
        "review_by": lv.review_by,
        "episodes": sug.episodes,
        "state_labels": sug.state_labels,
        "templates": sug.templates,
    }


@router.get("")
async def list_plans(
    user_id: Annotated[str, Depends(get_current_user_id)],
    session: AsyncSession = Depends(get_db),
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
) -> list[dict[str, Any]]:
    svc = PlanCheckService(session, quote_svc, _state_provider(baserate_svc))
    evaluated = await svc.evaluate_open_sorted(_today_ict(), user_id)
    return [plan_view(p, ev, px) for p, ev, px in evaluated]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    body: PlanCreate,
    user_id: Annotated[str, Depends(get_current_user_id)],
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        t = require_known_ticker(body.ticker)
        plan = await create_plan(
            session,
            user_id=user_id,
            ticker=t,
            title=body.title or f"Kế hoạch nắm giữ {t}",
            entry_price=body.entry_price,
            stop_price=body.stop_price,
            target_price=body.target_price,
            review_by=body.review_by,
            beliefs=[NewBelief(b.text, b.check_key) for b in body.beliefs],
            events=[NewEvent(e.text, e.expected_date) for e in body.events],
            note=body.note,
            today=_today_ict(),
        )
    except UnknownTickerError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidPlanLevelsError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await session.commit()
    return {"id": plan.id, "ticker": plan.ticker, "review_by": plan.review_by}


@router.post("/check")
async def check_now(
    user_id: Annotated[str, Depends(get_current_user_id)],
    session: AsyncSession = Depends(get_db),
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
) -> dict[str, Any]:
    svc = PlanCheckService(session, quote_svc, _state_provider(baserate_svc))
    changes = await svc.run(_today_ict(), user_id)
    await session.commit()
    return {
        "changed": [
            {"id": c.thesis_id, "ticker": c.ticker, "from": c.old_light, "to": c.new_light}
            for c in changes
        ]
    }


@router.post("/{plan_id}/explain")
async def explain(
    plan_id: int,
    user_id: Annotated[str, Depends(get_current_user_id)],
    session: AsyncSession = Depends(get_db),
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
    ai_client: Any = Depends(get_ai_client),
) -> dict[str, Any]:
    """Diễn giải kế hoạch bằng lời. AI chỉ nhận số liệu đã tính — không tự chấm, không đổi gì."""
    from src.ai.agents.plan_explainer import PlanExplainer  # noqa: PLC0415

    svc = PlanCheckService(session, quote_svc, _state_provider(baserate_svc))
    found = await svc.evaluate_one(plan_id, user_id, _today_ict())
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy kế hoạch."
        )
    plan = plan_view(*found)
    baserate: dict[str, Any] | None = None
    try:
        rep = await baserate_svc.analyze(plan["ticker"])
        baserate = {
            "trang_thai": {k: FEATURE_LABELS.get(k, {}).get(v, v) for k, v in rep.state.items()},
            "do_tin_cay": rep.confidence,
            "goi_y_thong_ke": rep.suggestion,
            "ket_qua": {
                f"{h}_phien": {
                    "xac_suat_lai": o.win_prob,
                    "muc_nen_cua_ma": o.base_win_rate,
                    "trung_vi_loi_nhuan": o.median_return,
                    "muc_sut_trung_binh": o.avg_max_drawdown,
                    "so_dot": o.episodes,
                }
                for h, o in rep.outcomes.items()
            },
        }
    except Exception:  # noqa: BLE001 — thiếu tiền lệ vẫn giải thích được phần kế hoạch
        baserate = None
    try:
        out = await PlanExplainer(ai_client).explain(plan, baserate)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=hide_exc(exc, "AI chưa giải thích được")
        ) from exc
    return out.model_dump()
