"""Scheduled market jobs (owner: market). The bot only registers the times.

market is upstream: it must not import portfolio/thesis/watchlist/readmodel, so the
ticker universe is passed in by the caller. Errors propagate to the caller (the bot
task wrapped by ``@guarded``), which records them in the scheduler monitor.

Log event names keep their historical ``scheduler.*`` prefix so dashboards and
alerts built on them keep working.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any

from src.platform.logging import get_logger

logger = get_logger(__name__)

_ICT = dt.timezone(dt.timedelta(hours=7))

# ---------------------------------------------------------------------------
# market.eod_close_capture (14:50 + 15:05 ICT)
# ---------------------------------------------------------------------------
EOD_CLOSE_RETRY_SECS = 5 * 60  # retry once if the adapter fails


async def capture_eod_close(tickers: list[str]) -> Any:
    """Capture the official close for ``tickers`` (one QuoteService call)."""
    from src.market.price_reconciliation import SessionPriceReconciler  # noqa: PLC0415
    from src.platform.bootstrap import get_ohlcv_service, get_quote_service  # noqa: PLC0415

    # VCI-first: close from the official VCI daily candle; no candle → VCI price board.
    reconciler = SessionPriceReconciler(ohlcv_service=get_ohlcv_service())
    return await get_quote_service().capture_eod_close(
        tickers,
        now=dt.datetime.now(tz=_ICT),
        reconciler=reconciler,
    )


async def run_eod_close_capture(tickers: list[str]) -> Any:
    """Capture closes, retrying once after EOD_CLOSE_RETRY_SECS on adapter error.

    Raises RuntimeError when the retry fails too. Returns the capture result;
    ``result.pending`` lists tickers whose exchange has not closed yet.
    """
    result = await capture_eod_close(tickers)
    if result.error is not None:
        logger.warning(
            "scheduler.eod_close_capture.retrying",
            error=result.error,
            retry_in_secs=EOD_CLOSE_RETRY_SECS,
        )
        await asyncio.sleep(EOD_CLOSE_RETRY_SECS)
        result = await capture_eod_close(tickers)
    if result.error is not None:
        raise RuntimeError(result.error)
    logger.info(
        "scheduler.eod_close_capture.done",
        session_date=result.session_date,
        requested=result.requested,
        captured=result.captured,
        no_match=result.no_match,
        pending=result.pending,
        from_candle=result.from_candle,
        flagged=result.flagged,
    )
    return result
