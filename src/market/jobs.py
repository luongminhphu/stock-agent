"""Scheduled market jobs (owner: market). The bot only registers the times.

market is upstream: it must not import portfolio/thesis/watchlist/readmodel, so the
ticker universe is passed in by the caller. Errors propagate to the caller (the bot
task wrapped by ``@guarded``), which records them in the scheduler monitor.

Log event names keep their historical ``scheduler.*`` prefix so dashboards and
alerts built on them keep working.

Jobs:
    market.eod_close_capture       14:50 + 15:05 ICT (registered in bot/scheduler.py)
    market.corporate_actions_sync  intended 17:30 ICT trading days, catch-up until 21:00;
                                   exposed as ``CorporateActionSyncJob`` (``@guarded``), not
                                   registered in the bot yet (separate bot PR)
"""

from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

import httpx

from src.market.baserate import MARKET_INDEXES
from src.market.corporate_actions import CorporateActionRepository, sync_from_vci
from src.platform.logging import get_logger
from src.platform.scheduling import JobSpec, guarded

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


# ---------------------------------------------------------------------------
# market.corporate_actions_sync (intended slot: 17:30 ICT trading days, catch-up until 21:00)
# ---------------------------------------------------------------------------
# Not registered yet: the bot PR adds a ``tasks.loop`` at 17:30 ICT whose body awaits
# ``CorporateActionSyncJob.run`` (built by ``platform.bootstrap.build_corporate_action_sync_job``).
# 17:30 is after the 15:05 close capture and leaves VCI time to publish the day's events.
JOB_CORPORATE_ACTIONS_SYNC = JobSpec(
    "market.corporate_actions_sync",
    slot_ict=dt.time(17, 30),
    catchup_until_ict=dt.time(21, 0),
)
CORPORATE_ACTIONS_FULL_FROM = dt.date(2000, 1, 1)  # first sync of a ticker: whole history
CORPORATE_ACTIONS_TAIL_DAYS = 400  # later syncs: re-read the last ~13 months
CORPORATE_ACTIONS_TIMEOUT_SECS = 15.0


@dataclass(frozen=True)
class CorporateActionSyncResult:
    tickers: int
    inserted: int
    failed: tuple[str, ...]


async def sync_corporate_actions(
    tickers: Iterable[str],
    *,
    session_factory: Callable[[], Any],
    client: httpx.AsyncClient,
    today: dt.date | None = None,
) -> CorporateActionSyncResult:
    """Insert missing VCI corporate events for ``tickers`` (one transaction per ticker).

    Idempotent: rows are keyed (ticker, ex_date, kind) and inserted only when absent, so a
    re-run inserts nothing and never overwrites a manual row. A ticker with no stored event
    is read from 2000; others from the last ``CORPORATE_ACTIONS_TAIL_DAYS`` days. Indices are
    skipped. One ticker failing does not stop the others; failures are returned.
    """
    end = today or dt.datetime.now(tz=_ICT).date()
    names = sorted({t.strip().upper() for t in tickers if t and t.strip()} - MARKET_INDEXES)
    inserted, failed = 0, []
    for ticker in names:
        try:
            async with session_factory() as session:
                known = await CorporateActionRepository(session).list_for(ticker)
                start = (
                    end - dt.timedelta(days=CORPORATE_ACTIONS_TAIL_DAYS)
                    if known
                    else CORPORATE_ACTIONS_FULL_FROM
                )
                inserted += await sync_from_vci(
                    session, ticker, client=client, from_date=start, to_date=end
                )
                await session.commit()
        except Exception as exc:  # noqa: BLE001 — keep syncing the other tickers
            failed.append(ticker)
            logger.warning(
                "market.corporate_actions_sync.ticker_failed",
                ticker=ticker,
                error_type=type(exc).__name__,
            )
    result = CorporateActionSyncResult(tickers=len(names), inserted=inserted, failed=tuple(failed))
    logger.info(
        "market.corporate_actions_sync.done",
        tickers=result.tickers,
        inserted=result.inserted,
        failed=len(result.failed),
    )
    return result


class CorporateActionSyncJob:
    """Daily corporate-action sync under ``@guarded`` (trading calendar, ledger, catch-up).

    ``tickers_provider`` returns the known tickers (holdings, watchlist, plans); market cannot
    read those tables itself, so ``platform.bootstrap`` injects the readmodel provider.
    ``client_factory`` builds the HTTP client (tests pass one with a mock transport).
    """

    def __init__(
        self,
        tickers_provider: Callable[[], Awaitable[Iterable[str]]],
        session_factory: Callable[[], Any],
        *,
        monitor: Any | None = None,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self._tickers = tickers_provider
        self._sf = session_factory
        self._monitor = monitor  # read by @guarded
        self._client_factory = client_factory or (
            lambda: httpx.AsyncClient(timeout=CORPORATE_ACTIONS_TIMEOUT_SECS)
        )
        self.last_result: CorporateActionSyncResult | None = None

    @guarded(JOB_CORPORATE_ACTIONS_SYNC)
    async def run(self) -> None:
        """Sync every known ticker; raise if any failed so the ledger allows a retry."""
        tickers = list(await self._tickers())
        async with self._client_factory() as client:
            result = await sync_corporate_actions(tickers, session_factory=self._sf, client=client)
        self.last_result = result
        if result.failed:
            raise RuntimeError(
                f"corporate actions sync failed for {len(result.failed)}/{result.tickers} tickers"
            )
