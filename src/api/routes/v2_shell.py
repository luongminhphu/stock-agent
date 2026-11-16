"""v2 shell routes — data shared by every /app screen.

Owner: api segment (thin adapter). Logic in readmodel.shell_query.

Endpoints (mounted under /api/v2, owner-only):
    GET /shell/market-strip — index quotes + time of the numbers. A provider failure
                              returns 200 with ``meta.partial = ["quotes"]`` so the
                              shell still renders.
    GET /symbols?q=&limit=  — ticker search for the search box.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db, get_ohlcv_service, get_quote_service
from src.api.dto.v2 import Envelope, Meta
from src.api.dto.v2.shell import MarketStripOut, StripItemOut, SymbolHitOut, SymbolSearchOut
from src.market.ohlcv_service import _today_ict
from src.market.registry import registry
from src.platform.logging import get_logger
from src.readmodel.shell_query import SEARCH_LIMIT_MAX, market_strip, search_for_user

logger = get_logger(__name__)

router = APIRouter(tags=["v2-shell"])


def _ohlcv_or_none() -> Any:
    """Daily bars are an optional fallback for the strip; never fail the request on them."""
    try:
        return get_ohlcv_service()
    except Exception:  # noqa: BLE001 — not bootstrapped / not configured
        return None


@router.get("/shell/market-strip", response_model=Envelope[MarketStripOut])
async def get_market_strip(
    quote_svc: Any = Depends(get_quote_service),
    ohlcv_svc: Any = Depends(_ohlcv_or_none),
) -> Envelope[MarketStripOut]:
    partial: list[str] = []
    try:
        items = await market_strip(quote_svc, ohlcv_svc)
    except Exception as exc:  # noqa: BLE001 — the strip is optional chrome
        logger.warning("api.v2.market_strip_failed", error_type=type(exc).__name__)
        items, partial = [], ["quotes"]
    out = MarketStripOut(
        items=[StripItemOut(**vars(i)) for i in items],
        as_of_time=max((i.at for i in items), default=None),
    )
    return Envelope(
        data=out,
        meta=Meta(as_of=_today_ict(), generated_at=datetime.now(UTC), partial=partial),
    )


@router.get("/symbols", response_model=Envelope[SymbolSearchOut])
async def search_symbols(
    q: Annotated[str, Query(min_length=1, max_length=40)],
    limit: Annotated[int, Query(ge=1, le=SEARCH_LIMIT_MAX)] = 8,
    session: AsyncSession = Depends(get_db),
) -> Envelope[SymbolSearchOut]:
    hits = await search_for_user(session, registry, q, limit)
    return Envelope(
        data=SymbolSearchOut(query=q.strip(), items=[SymbolHitOut(**vars(h)) for h in hits]),
        meta=Meta(generated_at=datetime.now(UTC)),
    )
