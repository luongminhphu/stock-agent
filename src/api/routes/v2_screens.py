"""v2 screen routes — one read per /app screen.

Owner: api segment (thin adapter). Logic in readmodel.*_screen.

Endpoints (mounted under /api/v2, owner-only):
    GET /screens/board — "Danh mục": holdings + watchlist with precedent evidence,
                         natural frequencies and stored plan lights.
    GET /screens/today?phase=morning|session|eod — "Hôm nay": stored brief, attention,
                         plan lights, today's decisions. No phase → from ICT time.
    GET /screens/market — "Thị trường": indices, market mood, sector heatmap of followed
                         tickers, upcoming catalysts, VN-Index precedent stories (RRG loads
                         lazily elsewhere).
    GET /screens/derivatives — "Phái sinh": VN30F contracts, basis vs history, VN30
                         precedents, futures book, hedge plan for open stock positions,
                         VN30 + basis precedent stories.
    GET /screens/plans — "Kế hoạch": open plans, decision journal + lessons, and how past
                         decisions turned out (natural frequency + accuracy ledger), plus
                         ``decision_stats`` of real closed trades (StatsService injected).
    GET /screens/ticker/{ticker} — "Chi tiết mã": quote, precedents, 120 closes, plan,
                         position, last 10 decisions. Unknown ticker → 404 TICKER_NOT_FOUND.
                         The plan carries its stored invalidation rules and today's status.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query

from src.api.deps import (
    get_baserate_service,
    get_current_user_id,
    get_derivatives_service,
    get_ohlcv_service,
    get_optional_stats_service,
    get_quote_service,
    get_session_factory,
)
from src.api.dto.v2 import TICKER_PATTERN, Envelope, Meta
from src.api.dto.v2.screens import (
    BoardScreenOut,
    DerivativesScreenOut,
    MarketScreenOut,
    PlansScreenOut,
    TickerScreenOut,
    TodayScreenOut,
)
from src.api.errors import api_error
from src.market.ohlcv_service import _today_ict
from src.market.registry import registry
from src.readmodel.board_screen import BoardScreenQuery
from src.readmodel.derivatives_screen import DerivativesScreenQuery
from src.readmodel.market_screen import MarketScreenQuery
from src.readmodel.plans_screen import PlansScreenQuery
from src.readmodel.screen_cache import cached_screen
from src.readmodel.ticker_screen import TickerScreenQuery
from src.readmodel.today_screen import TodayScreenQuery, default_phase

router = APIRouter(prefix="/screens", tags=["v2-screens"])


@router.get("/board", response_model=Envelope[BoardScreenOut])
async def get_board_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
    session_factory: Any = Depends(get_session_factory),
    stats_svc: Any = Depends(get_optional_stats_service),
) -> Envelope[BoardScreenOut]:
    today = _today_ict()
    data, partial, at = await cached_screen(
        "screen_board",
        user_id,
        lambda: BoardScreenQuery(session_factory, quote_svc, baserate_svc, stats_svc).run(
            user_id, today
        ),
        extra=str(today),
    )
    return Envelope(
        data=BoardScreenOut.model_validate(data),
        meta=Meta(as_of=today, generated_at=at, partial=partial),
    )


@router.get("/ticker/{ticker}", response_model=Envelope[TickerScreenOut])
async def get_ticker_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    ticker: Annotated[str, Path(pattern=TICKER_PATTERN)],
    quote_svc: Any = Depends(get_quote_service),
    baserate_svc: Any = Depends(get_baserate_service),
    ohlcv_svc: Any = Depends(get_ohlcv_service),
    session_factory: Any = Depends(get_session_factory),
    stats_svc: Any = Depends(get_optional_stats_service),
) -> Envelope[TickerScreenOut]:
    info = registry.get(ticker)
    if info is None:
        raise api_error(404, "TICKER_NOT_FOUND", f"Không tìm thấy Ticker {ticker}.")
    data, partial, at = await cached_screen(
        "screen_ticker",
        user_id,
        lambda: TickerScreenQuery(
            session_factory, quote_svc, baserate_svc, ohlcv_svc, stats_svc
        ).run(user_id, ticker),
        extra=ticker.upper(),
    )
    data["name"] = info.name or None
    data["exchange"] = str(getattr(info.exchange, "value", info.exchange) or "") or None
    return Envelope(
        data=TickerScreenOut.model_validate(data),
        meta=Meta(as_of=_today_ict(), generated_at=at, partial=partial),
    )


@router.get("/today", response_model=Envelope[TodayScreenOut])
async def get_today_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    phase: Annotated[str | None, Query(pattern="^(morning|session|eod)$")] = None,
    session_factory: Any = Depends(get_session_factory),
) -> Envelope[TodayScreenOut]:
    now = datetime.now(UTC)
    ph = phase or default_phase(now)
    data, partial, at = await cached_screen(
        "screen_today",
        user_id,
        lambda: TodayScreenQuery(session_factory).run(user_id, ph, now),
        extra=f"{_today_ict()}:{ph}",
    )
    return Envelope(
        data=TodayScreenOut.model_validate(data),
        meta=Meta(as_of=_today_ict(), generated_at=at, partial=partial),
    )


@router.get("/market", response_model=Envelope[MarketScreenOut])
async def get_market_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    quote_svc: Any = Depends(get_quote_service),
    session_factory: Any = Depends(get_session_factory),
    baserate_svc: Any = Depends(get_baserate_service),
    stats_svc: Any = Depends(get_optional_stats_service),
) -> Envelope[MarketScreenOut]:
    data, partial, at = await cached_screen(
        "screen_market",
        user_id,
        lambda: MarketScreenQuery(
            session_factory,
            quote_svc,
            registry,
            baserate_service=baserate_svc,
            stats_service=stats_svc,
        ).run(user_id),
    )
    return Envelope(
        data=MarketScreenOut.model_validate(data),
        meta=Meta(as_of=_today_ict(), generated_at=at, partial=partial),
    )


@router.get("/derivatives", response_model=Envelope[DerivativesScreenOut])
async def get_derivatives_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    quote_svc: Any = Depends(get_quote_service),
    deriv_svc: Any = Depends(get_derivatives_service),
    session_factory: Any = Depends(get_session_factory),
    stats_svc: Any = Depends(get_optional_stats_service),
) -> Envelope[DerivativesScreenOut]:
    today = _today_ict()
    data, partial, at = await cached_screen(
        "screen_derivatives",
        user_id,
        lambda: DerivativesScreenQuery(session_factory, quote_svc, deriv_svc, stats_svc).run(
            user_id, today
        ),
        extra=str(today),
    )
    return Envelope(
        data=DerivativesScreenOut.model_validate(data),
        meta=Meta(as_of=today, generated_at=at, partial=partial),
    )


@router.get("/plans", response_model=Envelope[PlansScreenOut])
async def get_plans_screen(
    user_id: Annotated[str, Depends(get_current_user_id)],
    session_factory: Any = Depends(get_session_factory),
    stats_svc: Any = Depends(get_optional_stats_service),
) -> Envelope[PlansScreenOut]:
    data, partial, at = await cached_screen(
        "screen_plans",
        user_id,
        lambda: PlansScreenQuery(session_factory, stats_service=stats_svc).run(user_id),
    )
    return Envelope(
        data=PlansScreenOut.model_validate(data),
        meta=Meta(as_of=_today_ict(), generated_at=at, partial=partial),
    )
