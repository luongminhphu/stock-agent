"""v2 statistics routes — read-only precedent statistics (/api/v2/stats/*).

Owner: api segment (thin adapter). All numbers come from ``market.stats_service.StatsService``
(``platform.bootstrap.get_stats_service``); this module validates input, calls one service
method and maps the ``src.stats`` result to the two-layer DTO of ``dto/v2/stats.py``.

Endpoints (mounted under /api/v2, owner-only via ``require_api_access``):
    GET  /stats/{ticker}/baserate?condition=<json>&horizons=5,20,60,250
         Forward returns after a ``stats.conditions`` condition vs every day. Without
         ``condition`` the preset ``DEFAULT_CONDITION`` (close above MA200) is used and
         ``data.default_condition`` is true. Invalid JSON/condition → 422 INVALID_CONDITION.
    GET  /stats/{ticker}/drawdown | /valuation | /volregime | /seasonality
    GET  /stats/{ticker}/liquidity?position_value=<VND>
    GET  /stats/{ticker}/event?kind=earnings|ex_date
    GET  /stats/breadth?tickers=A,B   (default: VN30 list of Q1/2026)
    GET  /stats/extremes?tickers=A,B  (VN-Index is always included)
    POST /stats/portfolio   {"holdings": {"FPT": 120000000, ...}}
    POST /stats/decisions   {"trades": [{ticker, side, entry_date, exit_date, ...}]}

Rules: tickers are upper-cased and checked against the registry (market indexes allowed),
unknown → 404 TICKER_NOT_FOUND; at most 50 tickers and 200 trades. A whole analysis without
data returns 200 with ``data: null`` and the reason in ``summary`` / ``unavailable``.
Unexpected failures → 500 through ``hide_exc`` (never the exception text).

POST is used only because the inputs are bodies; nothing is written. Deriving the decision log
from the owner's closed trades belongs to PR 2G (portfolio + readmodel).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError

from src.api.deps import get_stats_service, get_symbol_registry
from src.api.dto.common import TICKER_PATTERN, TickerPath
from src.api.dto.v2 import Envelope, Meta
from src.api.dto.v2.stats import (
    MAX_POSITION_VALUE,
    MAX_TICKERS,
    BaseRateData,
    BreadthData,
    DecisionsData,
    DecisionsIn,
    DrawdownData,
    EventData,
    ExtremesData,
    LiquidityData,
    PortfolioData,
    PortfolioIn,
    SeasonalityData,
    StatsOut,
    ValuationData,
    VolRegimeData,
    from_baserate,
    from_breadth,
    from_decisions,
    from_drawdown,
    from_event_study,
    from_extremes,
    from_liquidity,
    from_portfolio,
    from_seasonality,
    from_valuation,
    from_vol_regime,
    unavailable_out,
)
from src.api.errors import api_error, hide_exc
from src.market.baserate import MARKET_INDEXES
from src.market.ohlcv_service import _today_ict
from src.market.stats_service import ETF_SYMBOL
from src.stats.common import Unavailable
from src.stats.conditions import Condition, parse_condition

router = APIRouter(prefix="/stats", tags=["v2-stats"])

DEFAULT_CONDITION: dict[str, Any] = {"type": "price_vs_ma", "window": 200, "side": "above"}
DEFAULT_HORIZONS = "5,20,60,250"
MAX_HORIZONS = 6
MAX_HORIZON = 250
MAX_CONDITION_CHARS = 2000
MAX_LIST_CHARS = 600
_TICKER_RE = re.compile(TICKER_PATTERN)
_FAILED = "Không tính được thống kê, thử lại sau."

StatsService = Any
Registry = Any


# ── helpers ──────────────────────────────────────────────────────────────────


def _known(ticker: str, registry: Registry) -> str:
    t = ticker.strip().upper()
    if t not in MARKET_INDEXES and registry.get(t) is None:
        raise api_error(404, "TICKER_NOT_FOUND", f"Không tìm thấy Ticker {t}.")
    return t


def _ticker_list(raw: str | None, registry: Registry) -> list[str]:
    """``"fpt, VCB"`` -> ``["FPT", "VCB"]`` (deduplicated, validated, at most 50)."""
    names: dict[str, None] = {}
    for part in (raw or "").split(","):
        t = part.strip().upper()
        if not t:
            continue
        if not _TICKER_RE.match(t):
            raise api_error(
                422, "INVALID_TICKERS", "Danh sách Ticker không hợp lệ (ví dụ FPT,VCB,HPG)."
            )
        names.setdefault(t, None)
    if len(names) > MAX_TICKERS:
        raise api_error(422, "TOO_MANY_TICKERS", f"Tối đa {MAX_TICKERS} Ticker mỗi lần.")
    unknown = [t for t in names if t not in MARKET_INDEXES and registry.get(t) is None]
    if unknown:
        raise api_error(404, "TICKER_NOT_FOUND", f"Không tìm thấy Ticker {', '.join(unknown)}.")
    return list(names)


def _horizons(raw: str) -> tuple[int, ...]:
    try:
        values = sorted({int(p) for p in raw.split(",") if p.strip()})
    except ValueError:
        values = []
    if not values or len(values) > MAX_HORIZONS or not all(1 <= v <= MAX_HORIZON for v in values):
        raise api_error(
            422,
            "INVALID_HORIZONS",
            f"Horizon là số phiên từ 1 đến {MAX_HORIZON}, cách nhau bởi dấu phẩy "
            f"(tối đa {MAX_HORIZONS} mốc, ví dụ 5,20,60,250).",
        )
    return tuple(values)


def _condition(raw: str | None) -> tuple[Condition, bool]:
    if raw is None or not raw.strip():
        return parse_condition(DEFAULT_CONDITION), True
    try:
        return parse_condition(raw), False
    except ValidationError as exc:
        fields = sorted(
            {
                ".".join(str(p) for p in err["loc"] if not isinstance(p, int))
                for err in exc.errors()
                if err.get("loc")
            }
            - {""}
        )
        where = f" Kiểm tra trường: {', '.join(fields[:5])}." if fields else ""
        raise api_error(
            422,
            "INVALID_CONDITION",
            "Điều kiện không hợp lệ (JSON theo stats.conditions, ví dụ "
            '{"type":"price_vs_ma","window":200,"side":"above"}).' + where,
        ) from None


def _envelope(body: StatsOut[Any]) -> Envelope[Any]:
    return Envelope(data=body, meta=Meta(as_of=_today_ict(), generated_at=datetime.now(UTC)))


async def _run(
    analysis: str,
    call: Callable[[], Awaitable[Any]],
    present: Callable[[Any], StatsOut[Any]],
    **ctx: Any,
) -> Envelope[Any]:
    """Call the service, map the result; ``Unavailable`` -> 200 with ``data: null``."""
    try:
        result = await call()
        body = (
            unavailable_out(analysis, result)
            if isinstance(result, Unavailable)
            else present(result)
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — reported with a trace id, never str(exc)
        raise HTTPException(
            status_code=500,
            detail={
                "code": "STATS_FAILED",
                "message": hide_exc(
                    exc, _FAILED, event="api.stats.failed", analysis=analysis, **ctx
                ),
            },
        ) from None
    return _envelope(body)


Svc = Annotated[StatsService, Depends(get_stats_service)]
Reg = Annotated[Registry, Depends(get_symbol_registry)]


# ── per ticker ───────────────────────────────────────────────────────────────


@router.get("/{ticker}/baserate", response_model=Envelope[StatsOut[BaseRateData]])
async def get_baserate(
    ticker: TickerPath,
    svc: Svc,
    registry: Reg,
    condition: Annotated[str | None, Query(max_length=MAX_CONDITION_CHARS)] = None,
    horizons: Annotated[str, Query(max_length=60)] = DEFAULT_HORIZONS,
) -> Envelope[Any]:
    t = _known(ticker, registry)
    cond, is_default = _condition(condition)
    hs = _horizons(horizons)
    note = (
        f"Điều kiện mặc định: {cond.label_vi()} (không truyền condition)." if is_default else None
    )
    return await _run(
        "baserate",
        lambda: svc.baserate(t, cond, hs),
        lambda r: from_baserate(r, default_condition=is_default, note=note),
        ticker=t,
    )


@router.get("/{ticker}/drawdown", response_model=Envelope[StatsOut[DrawdownData]])
async def get_drawdown(ticker: TickerPath, svc: Svc, registry: Reg) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run("drawdown", lambda: svc.drawdown(t), from_drawdown, ticker=t)


@router.get("/{ticker}/valuation", response_model=Envelope[StatsOut[ValuationData]])
async def get_valuation(ticker: TickerPath, svc: Svc, registry: Reg) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run("valuation", lambda: svc.valuation(t), from_valuation, ticker=t)


@router.get("/{ticker}/volregime", response_model=Envelope[StatsOut[VolRegimeData]])
async def get_vol_regime(ticker: TickerPath, svc: Svc, registry: Reg) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run("volregime", lambda: svc.vol_regime(t), from_vol_regime, ticker=t)


@router.get("/{ticker}/liquidity", response_model=Envelope[StatsOut[LiquidityData]])
async def get_liquidity(
    ticker: TickerPath,
    svc: Svc,
    registry: Reg,
    position_value: Annotated[float | None, Query(gt=0, le=MAX_POSITION_VALUE)] = None,
) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run(
        "liquidity", lambda: svc.liquidity(t, position_value), from_liquidity, ticker=t
    )


@router.get("/{ticker}/event", response_model=Envelope[StatsOut[EventData]])
async def get_event_study(
    ticker: TickerPath,
    svc: Svc,
    registry: Reg,
    kind: Annotated[Literal["earnings", "ex_date"], Query()],
) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run(
        "event",
        lambda: svc.event_study(t, kind),
        lambda r: from_event_study(r, kind),
        ticker=t,
    )


@router.get("/{ticker}/seasonality", response_model=Envelope[StatsOut[SeasonalityData]])
async def get_seasonality(ticker: TickerPath, svc: Svc, registry: Reg) -> Envelope[Any]:
    t = _known(ticker, registry)
    return await _run("seasonality", lambda: svc.seasonality(t), from_seasonality, ticker=t)


# ── baskets ──────────────────────────────────────────────────────────────────


@router.get("/breadth", response_model=Envelope[StatsOut[BreadthData]])
async def get_breadth(
    svc: Svc,
    registry: Reg,
    tickers: Annotated[str | None, Query(max_length=MAX_LIST_CHARS)] = None,
) -> Envelope[Any]:
    names = _ticker_list(tickers, registry)
    return await _run("breadth", lambda: svc.breadth(names or None), from_breadth)


@router.get("/extremes", response_model=Envelope[StatsOut[ExtremesData]])
async def get_extremes(
    svc: Svc,
    registry: Reg,
    tickers: Annotated[str | None, Query(max_length=MAX_LIST_CHARS)] = None,
) -> Envelope[Any]:
    names = _ticker_list(tickers, registry)
    return await _run("extremes", lambda: svc.extremes(names), from_extremes)


@router.post("/portfolio", response_model=Envelope[StatsOut[PortfolioData]])
async def post_portfolio(body: PortfolioIn, svc: Svc, registry: Reg) -> Envelope[Any]:
    holdings = {_known(t, registry): v for t, v in body.holdings.items()}
    return await _run(
        "portfolio",
        lambda: svc.portfolio(holdings),
        lambda r: from_portfolio(r.weights, r.correlation, r.concentration, r.bootstrap, r.crisis),
    )


@router.post("/decisions", response_model=Envelope[StatsOut[DecisionsData]])
async def post_decisions(body: DecisionsIn, svc: Svc, registry: Reg) -> Envelope[Any]:
    for t in {tr.ticker for tr in body.trades}:
        _known(t, registry)
    trades = [tr.to_closed_trade() for tr in body.trades]
    return await _run(
        "decisions",
        lambda: svc.decisions(trades),
        lambda r: from_decisions(r.report, r.etf, ETF_SYMBOL),
    )


__all__ = ["DEFAULT_CONDITION", "router"]
