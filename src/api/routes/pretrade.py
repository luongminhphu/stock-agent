"""Pre-trade check — POST /api/v1/pretrade/check.

Owner: api segment. Thin adapter: takes the intended order from the web UI, calls
``thesis.PreTradeService.check_card`` and returns the Base rate card
(``PreTradeCardResponse``). No verdict, confidence or buy/sell recommendation: the card is
historical statistics plus deterministic risk checks. No domain logic here.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import (
    get_current_user_id,
    get_db,
    get_market_regime_service,
    get_pretrade_agent,
    get_quote_service,
    get_ticker_context_service,
)
from src.api.dto.common import Ticker, V1RequestModel
from src.api.dto.v2.pretrade import PreTradeCardResponse
from src.api.errors import hide_exc
from src.platform.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/pretrade", tags=["pretrade"])


class PreTradeCheckRequest(V1RequestModel):
    """The order the investor is about to place; the card describes it with statistics."""

    ticker: Ticker
    intended_action: Literal["BUY", "SELL", "REDUCE", "HOLD"] = Field(
        "BUY", description="BUY mở/mua thêm · SELL đóng · REDUCE bán một phần · HOLD giữ"
    )
    quantity: int | None = Field(None, ge=1, le=10_000_000)


@router.post(
    "/check",
    response_model=PreTradeCardResponse,
    summary="Thẻ Base rate trước lệnh (Mua / Bán / Giảm / Giữ)",
)
async def pretrade_check(
    body: PreTradeCheckRequest,
    user_id: Annotated[str, Depends(get_current_user_id)],
    session: Annotated[AsyncSession, Depends(get_db)],
    quote_svc: Annotated[Any, Depends(get_quote_service)],
    agent: Annotated[Any, Depends(get_pretrade_agent)],
    regime_svc: Annotated[Any, Depends(get_market_regime_service)],
    tcs: Annotated[Any, Depends(get_ticker_context_service)],
) -> PreTradeCardResponse:
    """Same flow as Discord /pretrade; the card is stored as DecisionLog PRETRADE_ADVICE
    so the order recorded afterwards can link it (``advice_id``)."""
    from src.thesis.pretrade_service import PreTradeService

    svc = PreTradeService(
        session=session,
        quote_service=quote_svc,
        pretrade_agent=agent,
        market_regime_service=regime_svc,
        ticker_context_service=tcs,
    )
    try:
        card = await svc.check_card(
            ticker=body.ticker,
            user_id=user_id,
            intended_action=body.intended_action,
            quantity=body.quantity,
        )
    except ValidationError as exc:  # internal model error: never echo pydantic text
        logger.error("pretrade.api.invalid_model", ticker=body.ticker, error=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=hide_exc(exc, f"Không kiểm tra được {body.ticker.upper()}"),
        ) from exc
    except ValueError as exc:  # domain validation, Vietnamese message written by the service
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("pretrade.api.error", ticker=body.ticker, error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=hide_exc(exc, f"Không kiểm tra được {body.ticker.upper()}"),
        ) from exc
    try:
        return PreTradeCardResponse.from_card(card, svc.last_advice_id)
    except Exception as exc:  # wording guard or shape mismatch: a server bug, never shown
        logger.error("pretrade.api.card_invalid", ticker=body.ticker, error=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=hide_exc(exc, f"Không kiểm tra được {body.ticker.upper()}"),
        ) from exc
