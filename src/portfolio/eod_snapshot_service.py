"""EodSnapshotService — write end-of-day P&L snapshot per position to DB.

Owner: portfolio segment.

Called by: bot.EodPortfolioSnapshotScheduler at 15:20 ICT weekdays.
Reads from: PortfolioRepository (open positions) + QuoteService (closing prices).
Writes to: position_daily_snapshots (upsert — safe to re-run same day).

Design rules:
  - One row per (user_id, ticker, snapshot_date). UPSERT on conflict.
  - snapshot_date = today ICT (UTC+7), NOT UTC.
  - close_price = last quote from QuoteService (should still be in cache at 15:20).
  - If QuoteService fails for a ticker → skip that ticker, log warning, continue rest.
  - Never raises — all errors are caught and returned in `errors` dict.
  - Returns SnapshotResult with written/skipped counts for observability.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.db import AsyncSessionLocal, upsert_in_session
from src.platform.logging import get_logger
from src.portfolio.models import Position, PositionDailySnapshot
from src.portfolio.repository import PortfolioRepository

logger = get_logger(__name__)

_ICT = timedelta(hours=7)

# Timeout cho moi lan fetch quote. vnstock khong co timeout built-in —
# neu adapter hang, khong de caller (PUT edit/buy/sell, EOD job) treo vo han.
_QUOTE_TIMEOUT_SECS = 8.0


def _today_ict() -> date:
    """Return today's date in ICT (UTC+7)."""
    return (datetime.now(UTC) + _ICT).date()


@runtime_checkable
class QuoteServiceProtocol(Protocol):
    """Minimal contract EodSnapshotService needs from market segment."""

    async def get_quote(self, ticker: str) -> Any: ...


@dataclass
class SnapshotResult:
    """Result of a single record_eod_snapshot() call."""

    user_id: str
    snapshot_date: date
    written: int = 0
    skipped: int = 0
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return self.written + self.skipped


class EodSnapshotService:
    """Write EOD P&L snapshots for all open positions of a user.

    Usage::

        svc = EodSnapshotService(session=session, quote_service=get_quote_service())
        result = await svc.record_eod_snapshot(user_id="123456")
    """

    def __init__(
        self,
        session: AsyncSession,
        quote_service: QuoteServiceProtocol,
    ) -> None:
        if not isinstance(quote_service, QuoteServiceProtocol):
            raise TypeError(
                f"quote_service must implement QuoteServiceProtocol, "
                f"got: {type(quote_service).__name__}"
            )
        self._session = session
        self._repo = PortfolioRepository(session)
        self._quote_service = quote_service

    async def record_eod_snapshot(self, user_id: str) -> SnapshotResult:
        """Fetch all open positions + closing prices → upsert snapshots.

        Safe to re-run: UPSERT on (user_id, ticker, snapshot_date).
        Skips tickers where QuoteService fails — logs warning, continues rest.

        Returns SnapshotResult with written/skipped/errors counts.
        """
        snap_date = _today_ict()
        result = SnapshotResult(user_id=user_id, snapshot_date=snap_date)

        positions = await self._repo.list_open_positions(user_id)
        if not positions:
            logger.info("eod_snapshot.no_open_positions", user_id=user_id, date=str(snap_date))
            return result

        # D-31: one bulk quote call + one batched upsert instead of quote + upsert per
        # position. Per-ticker fallback keeps the old skip-and-continue semantics.
        close_prices = await self._fetch_close_prices(positions, result)
        to_write = [
            (pos, close_prices[pos.ticker]) for pos in positions if pos.ticker in close_prices
        ]
        if to_write:
            try:
                # SAVEPOINT: a failed batch must not abort the transaction (PostgreSQL).
                async with self._session.begin_nested():
                    await self._upsert_snapshots(to_write, snap_date)
                result.written += len(to_write)
                for pos, close_price in to_write:
                    logger.debug(
                        "eod_snapshot.written",
                        ticker=pos.ticker,
                        close_price=close_price,
                        date=str(snap_date),
                    )
            except Exception as exc:
                err_msg = str(exc)
                logger.error(
                    "eod_snapshot.upsert_failed",
                    tickers=[pos.ticker for pos, _ in to_write],
                    error=err_msg,
                )
                for pos, _ in to_write:
                    result.errors[pos.ticker] = err_msg
                    result.skipped += 1

        await self._session.commit()
        logger.info(
            "eod_snapshot.completed",
            user_id=user_id,
            date=str(snap_date),
            written=result.written,
            skipped=result.skipped,
            errors=list(result.errors.keys()),
        )
        return result

    async def get_latest_snapshots(self, user_id: str) -> list[PositionDailySnapshot]:
        """Return most recent snapshot per ticker for a user.

        Used by readmodel route as primary source for portfolio dashboard.
        Returns one row per ticker (latest snapshot_date).
        """
        # Subquery: max snapshot_date per (user_id, ticker)
        from sqlalchemy import func

        subq = (
            select(
                PositionDailySnapshot.ticker,
                func.max(PositionDailySnapshot.snapshot_date).label("max_date"),
            )
            .where(PositionDailySnapshot.user_id == user_id)
            .group_by(PositionDailySnapshot.ticker)
            .subquery()
        )

        stmt = (
            select(PositionDailySnapshot)
            .join(
                subq,
                (PositionDailySnapshot.ticker == subq.c.ticker)
                & (PositionDailySnapshot.snapshot_date == subq.c.max_date),
            )
            .where(PositionDailySnapshot.user_id == user_id)
            .order_by(PositionDailySnapshot.ticker)
        )
        rows = await self._session.execute(stmt)
        return list(rows.scalars().all())

    async def refresh_today_snapshot(self, position: Position) -> bool:
        """Cập nhật snapshot HÔM NAY của 1 ticker sau khi position thay đổi ngoài EOD.

        Dùng khi user buy/sell/edit/adjust position trong ngày: dashboard đọc
        get_latest_snapshots() (max date / ticker). Nếu chỉ update khi ĐÃ có
        row hôm nay thì trước 15:20 dashboard vẫn hiện snapshot hôm qua —
        sửa qty/avg_cost "thành công" nhưng bảng không đổi.

        - Có snapshot hôm nay → upsert qty/avg_cost (giữ close_price nếu quote fail).
        - Chưa có row hôm nay → TẠO mới (close_price từ quote, hoặc snapshot
          gần nhất, hoặc avg_cost). Không còn return False im lặng.
        - Không có quote realtime → fallback close_price như trên.

        Returns True nếu đã ghi snapshot. Never raises — lỗi quote chỉ log.
        """
        today = _today_ict()
        existing = await self._session.execute(
            select(PositionDailySnapshot).where(
                PositionDailySnapshot.user_id == position.user_id,
                PositionDailySnapshot.ticker == position.ticker,
                PositionDailySnapshot.snapshot_date == today,
            )
        )
        snap = existing.scalar_one_or_none()

        close_price = snap.close_price if snap is not None else None
        try:
            close_price = await self._fetch_close_price(position)
        except Exception as exc:
            logger.warning(
                "eod_snapshot.refresh_quote_failed",
                ticker=position.ticker,
                error=str(exc),
            )
            if close_price is None:
                close_price = await self._latest_close_price(position)
            if close_price is None:
                close_price = float(position.avg_cost)

        await self._upsert_snapshot(position, float(close_price), today)
        logger.info(
            "eod_snapshot.refreshed",
            ticker=position.ticker,
            qty=position.qty,
            avg_cost=position.avg_cost,
            created=snap is None,
        )
        return True

    async def refresh_after_trade(
        self,
        user_id: str,
        ticker: str,
        position_closed: bool = False,
    ) -> bool:
        """Refresh snapshot hôm nay sau buy/sell — dashboard phản ánh ngay.

        - position_closed=True (full sell) → XOÁ MỌI snapshot của ticker
          (mọi ngày, không chỉ hôm nay). Snapshot là derived read-model —
          source of truth là positions + trades; giữ row cũ của vị thế đã
          đóng chỉ tạo rủi ro "hồi sinh" ở bất kỳ consumer nào đọc
          get_latest_snapshots. EOD job chỉ ghi position đang mở nên ticker
          đã đóng không bao giờ có row mới lại.
        - Ngược lại → re-fetch position hiện tại và upsert snapshot.

        Returns True nếu snapshot bị thay đổi. Never raises — lỗi chỉ log,
        trade vẫn thành công (snapshot sẽ được EOD job sửa lại 15:20).
        """
        ticker = ticker.upper()
        try:
            if position_closed:
                await self._session.execute(
                    delete(PositionDailySnapshot).where(
                        PositionDailySnapshot.user_id == user_id,
                        PositionDailySnapshot.ticker == ticker,
                    )
                )
                logger.info("eod_snapshot.removed_closed_all_dates", ticker=ticker)
                return True

            position = await self._repo.get_open_position(user_id, ticker)
            if position is None:
                return False
            return await self.refresh_today_snapshot(position)
        except Exception as exc:
            logger.warning(
                "eod_snapshot.refresh_after_trade_failed",
                ticker=ticker,
                error=str(exc),
            )
            return False

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _latest_close_price(self, position: Position) -> float | None:
        """close_price của snapshot gần nhất cho ticker — None nếu chưa từng snapshot."""
        result = await self._session.execute(
            select(PositionDailySnapshot.close_price)
            .where(
                PositionDailySnapshot.user_id == position.user_id,
                PositionDailySnapshot.ticker == position.ticker,
            )
            .order_by(PositionDailySnapshot.snapshot_date.desc())
            .limit(1)
        )
        value = result.scalar_one_or_none()
        return float(value) if value is not None else None

    async def _fetch_close_prices(
        self, positions: list[Position], result: SnapshotResult
    ) -> dict[str, float]:
        """Closing price per position ticker, from one bulk quote call (D-31).

        Tickers missing from the bulk answer (or every ticker, if the bulk call fails
        or the quote service has no ``get_bulk_quotes``) fall back to the per-ticker
        ``_fetch_close_price``. A ticker whose price cannot be fetched is recorded in
        ``result.errors`` / ``result.skipped`` and left out of the returned map.
        """
        by_ticker: dict[str, Any] = {}
        bulk = getattr(self._quote_service, "get_bulk_quotes", None)
        if bulk is not None:
            try:
                quotes = await asyncio.wait_for(
                    bulk(sorted({p.ticker.upper() for p in positions})),
                    timeout=_QUOTE_TIMEOUT_SECS,
                )
                by_ticker = {str(q.ticker).upper(): q for q in quotes if q is not None}
            except Exception as exc:
                logger.debug("eod_snapshot.bulk_quote_failed", error=str(exc))

        prices: dict[str, float] = {}
        for pos in positions:
            try:
                quote = by_ticker.get(pos.ticker.upper())
                prices[pos.ticker] = (
                    _close_of(quote) if quote is not None else await self._fetch_close_price(pos)
                )
            except Exception as exc:
                err_msg = str(exc)
                logger.warning(
                    "eod_snapshot.price_fetch_failed",
                    ticker=pos.ticker,
                    error=err_msg,
                )
                result.errors[pos.ticker] = err_msg
                result.skipped += 1
        return prices

    async def _fetch_close_price(self, position: Position) -> float:
        """Fetch closing price from QuoteService. Raises on failure/timeout.

        asyncio.TimeoutError sau _QUOTE_TIMEOUT_SECS — caller bat nhu moi
        loi quote khac (fallback close cu / skip ticker), khong bao gio treo.
        """
        quote = await asyncio.wait_for(
            self._quote_service.get_quote(position.ticker),
            timeout=_QUOTE_TIMEOUT_SECS,
        )
        return _close_of(quote)

    async def _upsert_snapshot(
        self,
        position: Position,
        close_price: float,
        snap_date: date,
    ) -> None:
        """Upsert one PositionDailySnapshot row — idempotent."""
        await self._upsert_snapshots([(position, close_price)], snap_date)

    async def _upsert_snapshots(
        self,
        rows: list[tuple[Position, float]],
        snap_date: date,
    ) -> None:
        """Upsert PositionDailySnapshot rows in one INSERT … ON CONFLICT — idempotent."""
        values_by_ticker: dict[str, dict[str, Any]] = {}
        for position, close_price in rows:
            # Later rows win for a repeated ticker, as sequential upserts did.
            values_by_ticker[position.ticker] = _snapshot_values(position, close_price, snap_date)
        await upsert_in_session(
            self._session,
            PositionDailySnapshot,
            list(values_by_ticker.values()),
            conflict_columns=["user_id", "ticker", "snapshot_date"],
            update_columns=list(_SNAPSHOT_UPDATE_COLUMNS),
        )


def _close_of(quote: Any) -> float:
    # Wave C1: close = giá ATC do capture_eod_close ghi; price chỉ là fallback
    # (chưa chụp EOD / mã không khớp). Tránh ghi giá khớp 14:15 làm giá đóng cửa.
    close = getattr(quote, "close", None)
    return float(close if close is not None else quote.price)


# Columns refreshed on conflict (uq_position_daily_snapshot = user_id, ticker, snapshot_date).
_SNAPSHOT_UPDATE_COLUMNS = (
    "qty",
    "avg_cost",
    "close_price",
    "cost_basis",
    "market_value",
    "unrealized_pnl",
    "unrealized_pct",
    "thesis_id",
    "created_at",
)


def _snapshot_values(position: Position, close_price: float, snap_date: date) -> dict[str, Any]:
    cost_basis = position.avg_cost * position.qty
    market_value = close_price * position.qty
    unrealized_pnl = (close_price - position.avg_cost) * position.qty
    unrealized_pct = (unrealized_pnl / cost_basis * 100) if cost_basis else 0.0
    return {
        "user_id": position.user_id,
        "ticker": position.ticker,
        "snapshot_date": snap_date,
        "qty": position.qty,
        "avg_cost": position.avg_cost,
        "close_price": close_price,
        "cost_basis": cost_basis,
        "market_value": market_value,
        "unrealized_pnl": round(unrealized_pnl, 2),
        "unrealized_pct": round(unrealized_pct, 4),
        "thesis_id": position.thesis_id,
        "created_at": datetime.now(UTC),
    }


async def refresh_snapshot_after_commit(
    quote_service: Any,
    user_id: str,
    ticker: str,
    *,
    position_closed: bool = False,
) -> None:
    """Refresh today's snapshot of ``ticker`` once a position change HAS committed.

    Post-commit hook shared by every write path that changes a position
    (buy / sell / stock adjustment / direct edit), whatever the adapter.

      1. The caller commits FIRST: positions/trades are the source of truth.
      2. This runs AFTER, on its own session, so it reads the committed position
         and a snapshot failure (quote hang / DB error) can never roll back the trade.

    Snapshots are only a close-price fallback for the dashboard; when this step
    fails the 15:20 EOD job repairs it. Never raises.
    """
    try:
        async with AsyncSessionLocal() as snap_session:
            eod_svc = EodSnapshotService(session=snap_session, quote_service=quote_service)
            await eod_svc.refresh_after_trade(user_id, ticker, position_closed=position_closed)
            await snap_session.commit()
    except Exception as exc:  # noqa: BLE001 — post-commit side effect must never raise
        logger.warning(
            "portfolio.snapshot_refresh_after_commit_failed",
            ticker=ticker,
            position_closed=position_closed,
            error=str(exc),
            exc_info=True,
        )
