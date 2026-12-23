"""FastAPI dependency injection.

Owner: api segment.
Provides reusable Depends() callables for all routes.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.bootstrap import (
    get_ai_client as _get_ai_client,
)
from src.platform.bootstrap import (
    get_briefing_agent as _get_briefing_agent,
)
from src.platform.bootstrap import (
    get_market_regime_service as _get_market_regime_svc,
)
from src.platform.bootstrap import (
    get_ohlcv_service as _get_ohlcv_svc,
)
from src.platform.bootstrap import (
    get_pretrade_agent as _get_pretrade_agent,
)
from src.platform.bootstrap import (
    get_quote_service as _get_qs,
)
from src.platform.bootstrap import (
    get_replay_agent as _get_replay_agent,
)
from src.platform.bootstrap import (
    get_stats_service as _get_stats_svc,
)
from src.platform.bootstrap import (
    get_thesis_review_agent as _get_agent,
)
from src.platform.bootstrap import (
    get_thesis_suggest_agent as _get_suggest_agent,
)
from src.platform.bootstrap import (
    get_ticker_context_service as _get_tcs,
)
from src.platform.db import AsyncSessionLocal
from src.readmodel.screen_cache import evict_screens


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
    # After the commit (D-28): the write middleware runs before this teardown, so a screen
    # read in between could cache pre-commit rows; this second eviction removes them.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        evict_screens()


def get_session_factory() -> Any:
    """Session factory for screen queries that open one session per panel (v2 readmodel)."""
    return AsyncSessionLocal


async def get_current_user_id() -> str:
    """Return the single owner's user_id from settings.

    Single-user app: no session/auth needed.
    OWNER_USER_ID in .env must match the Discord user ID of the owner.
    """
    from src.platform.config import settings

    if not settings.owner_user_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OWNER_USER_ID not configured. Set it in .env.",
        )
    return settings.owner_user_id


def resolve_user_id(request: Request) -> str:
    """Resolve user_id cho route co 2 dang URL: /x/{user_id}/y va /x/y.

    - Co path param ``user_id`` (multi-user URL)  -> dung no.
    - Khong co (single-user alias URL)             -> settings.owner_user_id.
    - owner_user_id chua cau hinh                  -> 500 (giu nguyen contract cu
      cua ``_default_user_id`` trong cac route module).

    Cho phep khai bao 1 handler cho ca 2 URL bang decorator xep chong::

        @router.get("/dashboard/stats")
        @router.get("/dashboard/{user_id}/stats")
        async def get_stats(user_id: UserId, session: DbSession): ...
    """
    owner = default_user_id()
    path_uid = request.path_params.get("user_id")
    if path_uid and str(path_uid) != owner:
        # Single-user mode: the only principal is the owner. A different id in the
        # URL is an attempt to read someone else's data (IDOR) — refuse it.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN_USER", "message": "Không có quyền xem dữ liệu này."},
        )
    return owner


def default_user_id() -> str:
    """settings.owner_user_id hoac HTTP 500 neu chua cau hinh (single-user mode)."""
    from src.platform.config import settings

    if not settings.owner_user_id:
        raise HTTPException(
            status_code=500,
            detail="owner_user_id is not configured. Set it in .env for single-user mode.",
        )
    return settings.owner_user_id


# Annotated aliases — dung trong signature route de rut gon boilerplate.
DbSession = Annotated[AsyncSession, Depends(get_db)]
UserId = Annotated[str, Depends(resolve_user_id)]


def get_quote_service() -> object:
    return _get_qs()


def get_ticker_context_service() -> object:
    """Return the TickerContextService singleton (Wave B2).

    Owner: market segment. Used by GET /market/context/{ticker}.
    """
    return _get_tcs()


def get_pretrade_agent() -> object:
    """Return the PreTradeAgent singleton (owner: ai). Used by POST /pretrade/check (P1b)."""
    return _get_pretrade_agent()


def get_market_regime_service() -> object:
    """Return MarketRegimeService singleton (owner: market). None-safe for PreTradeService."""
    return _get_market_regime_svc()


def get_ohlcv_service() -> object:
    """Return the OHLCVService singleton (initialised at bootstrap).

    Owner: market segment.
    Used by GET /market/ohlcv/{ticker}.
    """
    return _get_ohlcv_svc()


def get_stats_service() -> object:
    """Return the StatsService singleton (owner: market). Used by /api/v2/stats/*."""
    return _get_stats_svc()


def get_optional_stats_service() -> object | None:
    """StatsService for screens where statistics are an optional panel (plans, ticker).

    None when bootstrap has not wired it, so the rest of the screen still renders.
    """
    try:
        return get_stats_service()
    except RuntimeError:
        return None


def get_baserate_service(
    ohlcv_svc: object = Depends(get_ohlcv_service),
) -> object:
    """BaseRateService — thống kê tiền lệ của chính mã (owner: market).

    Used by GET /market/baserate/{ticker}. Stateless per-request.
    """
    from src.market.baserate import BaseRateService

    return BaseRateService(ohlcv_service=ohlcv_svc)


_derivative_quote_source: object | None = None
_derivative_quote_source_ready = False


def get_derivatives_service(
    ohlcv_svc: object = Depends(get_ohlcv_service),
) -> object:
    """DerivativesService (owner: market). Nguồn giá HĐ (bảng giá VCI) tạo 1 lần, dùng chung."""
    global _derivative_quote_source, _derivative_quote_source_ready
    from src.market.derivatives import DerivativesService

    if not _derivative_quote_source_ready:
        from src.market.adapters.factory import build_derivative_quote_source

        _derivative_quote_source = build_derivative_quote_source()
        _derivative_quote_source_ready = True
    return DerivativesService(ohlcv_service=ohlcv_svc, quote_source=_derivative_quote_source)


def get_thesis_review_agent() -> object:
    return _get_agent()


def get_thesis_suggest_agent() -> object:
    """Return the ThesisSuggestAgent singleton (initialised at bootstrap)."""
    return _get_suggest_agent()


def get_briefing_agent() -> object:
    return _get_briefing_agent()


def get_ai_client() -> object:
    """Return the AIClient singleton (initialised at bootstrap).

    Owner: ai segment.
    Routes that need to call AI directly (not via a dedicated agent) use this.
    """
    return _get_ai_client()


def get_ai_client_or_none() -> object | None:
    """The AIClient, or ``None`` when AI is off (no Perplexity key, or bootstrap not run).

    For optional AI features that degrade to "no text" instead of failing the request.
    """
    from src.platform.config import settings  # noqa: PLC0415

    if not settings.perplexity_api_key.get_secret_value():
        return None
    try:
        return _get_ai_client()
    except RuntimeError:
        return None


def get_symbol_registry() -> SymbolRegistry:  # type: ignore[name-defined]  # noqa: F821
    """Return a SymbolRegistry instance for ticker → metadata resolution.

    Owner: market segment.
    Used by routes that need company_name / sector context before calling AI agents.
    SymbolRegistry is stateless — safe to instantiate per-request.
    """
    from src.market.registry import registry

    return registry


async def get_thesis_service(
    session: AsyncSession = Depends(get_db),
) -> ThesisService:  # type: ignore[name-defined]  # noqa: F821
    from src.thesis.service import ThesisService

    return ThesisService(session=session)


async def get_review_service(
    session: AsyncSession = Depends(get_db),
    agent: object = Depends(get_thesis_review_agent),
    quote_svc: object = Depends(get_quote_service),
) -> ReviewService:  # type: ignore[name-defined]  # noqa: F821
    from src.thesis.review_service import ReviewService

    return ReviewService(
        session=session,
        agent=agent,  # type: ignore[arg-type]
        quote_service=quote_svc,  # type: ignore[arg-type]
        ticker_context_service=_get_tcs(),
    )


async def get_briefing_service(
    session: AsyncSession = Depends(get_db),
    quote_svc: Any = Depends(get_quote_service),
    briefing_agent: Any = Depends(get_briefing_agent),
) -> BriefingService:  # type: ignore[name-defined]  # noqa: F821
    from src.platform.bootstrap import build_briefing_service

    # Full context (Q6, owner-approved): same sources as the bot's /morning_brief.
    return build_briefing_service(session, quote_service=quote_svc, briefing_agent=briefing_agent)


async def get_scan_service(
    session: AsyncSession = Depends(get_db),
    quote_svc: object = Depends(get_quote_service),
) -> ScanService:  # type: ignore[name-defined]  # noqa: F821
    from src.watchlist.scan_service import ScanService

    return ScanService(session=session, quote_service=quote_svc, ticker_context_service=_get_tcs())


async def get_timeline_service(
    session: AsyncSession = Depends(get_db),
) -> ThesisTimelineService:  # type: ignore[name-defined]  # noqa: F821
    """DI factory for ThesisTimelineService (readmodel, read-only)."""
    from src.readmodel.timeline_service import ThesisTimelineService

    return ThesisTimelineService(session=session)


async def get_decision_service(
    session: AsyncSession = Depends(get_db),
    quote_svc: object = Depends(get_quote_service),
) -> DecisionService:  # type: ignore[name-defined]  # noqa: F821
    """DI factory for DecisionService.

    ReplayAgent is injected so analyze_decision() can be called directly
    from the API without needing the scheduler.
    """
    from src.thesis.decision_service import DecisionService

    return DecisionService(
        session=session,
        quote_service=quote_svc,
        replay_agent=_get_replay_agent(),
    )


async def get_lesson_service(
    session: AsyncSession = Depends(get_db),
) -> LessonService:  # type: ignore[name-defined]  # noqa: F821
    """DI factory for LessonService (read-only)."""
    from src.thesis.lesson_service import LessonService

    return LessonService(session=session)
