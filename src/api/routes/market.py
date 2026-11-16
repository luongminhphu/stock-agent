"""Market routes — expose real-time quote and OHLCV history data.

Owner: api segment.
All data comes from market segment services via dependency injection.
No business logic here.

Endpoints:
    GET /market/symbols/{ticker}        — registry metadata only
    GET /market/quote/{ticker}          — live quote via QuoteService (VCI → VNDirect)
    GET /market/context/{ticker}        — quote + MA/RSI/ATR/vol/52w + trend + source_quality
    GET /market/ohlcv/{ticker}          — OHLCV candle history (default: last 30 trading days)
    GET /market/baserate/{ticker}       — tiền lệ của chính mã ở trạng thái hiện tại (3–6 tháng)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.deps import (
    get_baserate_service,
    get_ohlcv_service,
    get_quote_service,
    get_ticker_context_service,
)
from src.api.dto.common import TickerPath
from src.api.dto.market import (
    BaseRateAnalogResponse,
    BaseRateOutcomeResponse,
    BaseRatePathResponse,
    BaseRateResponse,
    CalibrationBinResponse,
    CandleResponse,
    CompanyInfo,
    NextStepResponse,
    QuoteResponse,
    SignalRecordResponse,
    SymbolInfoResponse,
    TickerContextResponse,
    TrackRecordResponse,
)
from src.api.errors import hide_exc
from src.market.baserate import FEATURE_LABELS, BaseRateService
from src.market.baserate_actions import next_step
from src.market.ohlcv_service import OHLCVService, OHLCVServiceNotConfiguredError
from src.market.quote_service import QuoteService
from src.market.registry import SymbolNotFoundError, registry
from src.market.ticker_context import TickerContextService

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/symbols/{ticker}", response_model=SymbolInfoResponse)
async def get_symbol_info(ticker: TickerPath) -> SymbolInfoResponse:
    """Return registry metadata for a ticker."""
    try:
        info = registry.resolve(ticker.upper())
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker.upper()} trong danh sách niêm yết.",
        ) from exc
    return SymbolInfoResponse(
        ticker=info.ticker,
        name=info.name,
        exchange=info.exchange.value,
        sector=info.sector.value,
    )


@router.get("/quote/{ticker}", response_model=QuoteResponse)
async def get_quote(
    ticker: TickerPath,
    quote_svc: QuoteService = Depends(get_quote_service),
) -> QuoteResponse:
    """Return live quote for a ticker via ChainedAdapter (VCI → VNDirect)."""
    ticker = ticker.upper()

    # Validate ticker exists in registry before hitting external API
    try:
        info = registry.resolve(ticker)
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker} trong danh sách niêm yết.",
        ) from exc

    try:
        quote = await quote_svc.get_quote(ticker)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc, f"Chưa lấy được giá {ticker}"),
        ) from exc

    return QuoteResponse(
        ticker=quote.ticker,
        name=info.name,
        price=quote.price,
        change=quote.change,
        change_pct=quote.change_pct,
        volume=quote.volume,
        value=quote.value,
        open=quote.open,
        high=quote.high,
        low=quote.low,
        ref_price=quote.ref_price,
        ceiling=quote.ceiling,
        floor=quote.floor,
        is_ceiling=quote.is_ceiling,
        is_floor=quote.is_floor,
        formatted_price=quote.format_price(),
        formatted_change=quote.format_change(),
        timestamp=quote.timestamp,
    )


@router.get("/context/{ticker}", response_model=TickerContextResponse)
async def get_ticker_context(
    ticker: TickerPath,
    tcs: TickerContextService = Depends(get_ticker_context_service),
) -> TickerContextResponse:
    """Wave U2a: TickerContext cho FE — cùng nguồn AI review / stop-breach dùng.

    Thin adapter: map dataclass → DTO, không tính toán lại chỉ báo.
    """
    ticker = ticker.upper()
    try:
        info = registry.resolve(ticker)
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker} trong danh sách niêm yết.",
        ) from exc

    try:
        ctx = await tcs.get(ticker)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc, f"Chưa lấy được bối cảnh {ticker}"),
        ) from exc

    q = ctx.quote
    return TickerContextResponse(
        ticker=ctx.ticker,
        name=info.name,
        as_of=ctx.as_of,
        price=q.price,
        change=q.change,
        change_pct=q.change_pct,
        volume=q.volume,
        open=q.open,
        high=q.high,
        low=q.low,
        ref_price=q.ref_price,
        ceiling=q.ceiling,
        floor=q.floor,
        is_ceiling=q.is_ceiling,
        is_floor=q.is_floor,
        formatted_price=q.format_price(),
        ma20=ctx.ma20,
        ma50=ctx.ma50,
        rsi14=round(ctx.rsi14, 1) if ctx.rsi14 is not None else None,
        atr14=ctx.atr14,
        vol_ratio_20=round(ctx.vol_ratio_20, 2) if ctx.vol_ratio_20 is not None else None,
        hi_52w=ctx.hi_52w,
        lo_52w=ctx.lo_52w,
        dist_to_ma20_pct=round(ctx.dist_to_ma20_pct, 2)
        if ctx.dist_to_ma20_pct is not None
        else None,
        dist_to_hi_52w_pct=round(ctx.dist_to_hi_52w_pct, 2)
        if ctx.dist_to_hi_52w_pct is not None
        else None,
        bars=ctx.bars,
        trend_state=str(ctx.trend_state),
        source_quality=str(ctx.source_quality),
    )


@router.get("/ohlcv/{ticker}", response_model=list[CandleResponse])
async def get_ohlcv(
    ticker: TickerPath,
    days: int = Query(default=30, ge=5, le=180, description="Number of trading days to return"),
    ohlcv_svc: OHLCVService = Depends(get_ohlcv_service),
) -> list[CandleResponse]:
    """Return OHLCV candle history for a ticker.

    Used by the thesis detail price mini chart.
    Returns up to `days` most-recent 1D candles, oldest-first.
    """
    ticker = ticker.upper()

    # Validate ticker in registry
    try:
        registry.resolve(ticker)
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker} trong danh sách niêm yết.",
        ) from exc

    try:
        candles = await ohlcv_svc.get_latest_candles(ticker, n=days)
    except OHLCVServiceNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OHLCV service not configured.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc, f"Chưa lấy được dữ liệu nến {ticker}"),
        ) from exc

    return [
        CandleResponse(
            date=c.date,
            open=c.open,
            high=c.high,
            low=c.low,
            close=c.close,
            volume=c.volume,
        )
        for c in candles
    ]


@router.get("/baserate/{ticker}", response_model=BaseRateResponse)
async def get_base_rate(
    ticker: TickerPath,
    holding: bool = Query(default=False, description="Đang nắm mã này → bước tiếp theo khác"),
    svc: BaseRateService = Depends(get_baserate_service),
) -> BaseRateResponse:
    """Thống kê tiền lệ: các lần TRƯỚC ĐÂY mã ở cùng trạng thái, 60/120 phiên sau ra sao.

    Không dự báo. Xác suất đã co về mức nền của chính mã; luôn kèm số đợt độc lập.
    """
    ticker = ticker.upper()
    try:
        info = registry.resolve(ticker)
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker} trong danh sách niêm yết.",
        ) from exc

    try:
        rep = await svc.analyze(ticker)
    except OHLCVServiceNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OHLCV service not configured.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc, f"Chưa tính được Base rate {ticker}"),
        ) from exc

    resp = baserate_response(rep)
    resp.company = company_info(info)
    resp.next_step = NextStepResponse(**vars(next_step(rep, holding=holding)))
    return resp


@router.get("/baserate/{ticker}/track-record", response_model=TrackRecordResponse)
async def get_base_rate_track_record(
    ticker: TickerPath,
    svc: BaseRateService = Depends(get_baserate_service),
) -> TrackRecordResponse:
    """Kiểm chứng độ tin: chạy lại base rate tại các ngày trong quá khứ (chỉ dữ liệu tới ngày
    đó) và so với kết quả thực tế. Vài giây cho lần đầu, sau đó cache tới khi có nến mới."""
    ticker = ticker.upper()
    try:
        registry.resolve(ticker)
    except SymbolNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có Ticker {ticker} trong danh sách niêm yết.",
        ) from exc
    try:
        rec = await svc.track_record(ticker)
    except OHLCVServiceNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OHLCV service not configured.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=hide_exc(exc, f"Chưa tính được Backtest {ticker}"),
        ) from exc
    return TrackRecordResponse(
        **{k: v for k, v in vars(rec).items() if k not in ("signals", "calibration")},
        signals=[SignalRecordResponse(**vars(x)) for x in rec.signals.values()],
        calibration=[CalibrationBinResponse(**vars(b)) for b in rec.calibration],
    )


def baserate_response(rep: object) -> BaseRateResponse:
    """BaseRateReport (market.baserate) → DTO. Dùng chung cho cổ phiếu và VN30."""
    r: Any = rep
    return BaseRateResponse(
        ticker=r.ticker,
        as_of=r.as_of,
        state=r.state,
        state_labels={k: FEATURE_LABELS.get(k, {}).get(v, v) for k, v in r.state.items()},
        matched_on=list(r.matched_on),
        dropped=list(r.dropped),
        matching_days=r.matching_days,
        suggestion=r.suggestion,
        confidence=r.confidence,
        outcomes=[BaseRateOutcomeResponse(**vars(o)) for o in r.outcomes.values()],
        analogs=[BaseRateAnalogResponse(**vars(a)) for a in r.analogs],
        history_from=r.history_from,
        notes=r.notes,
        last_close=getattr(r, "last_close", None),
        path=BaseRatePathResponse(**vars(r.path)) if getattr(r, "path", None) else None,
    )


_SECTOR_VI = {
    "Banking": "Ngân hàng",
    "Real Estate": "Bất động sản",
    "Consumer Goods": "Hàng tiêu dùng",
    "Industrials": "Công nghiệp",
    "Technology": "Công nghệ",
    "Energy": "Năng lượng",
    "Materials": "Nguyên vật liệu",
    "Healthcare": "Y tế",
    "Utilities": "Tiện ích",
    "Financials": "Dịch vụ tài chính",
    "Telecoms": "Viễn thông",
    "Other": "Khác",
}


def company_info(info: Any) -> CompanyInfo:
    """SymbolInfo (registry) → thông tin nhận diện công ty cho UI."""
    sector = str(getattr(info.sector, "value", info.sector))
    name = str(info.name or "").strip()
    return CompanyInfo(
        name=name or info.ticker,
        exchange=str(getattr(info.exchange, "value", info.exchange)),
        sector=_SECTOR_VI.get(sector, sector),
        name_verified=bool(name) and name.upper() != info.ticker.upper(),
    )
