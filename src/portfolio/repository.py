"""PortfolioRepository — DB access for Position, Trade, and DividendRecord models.

Owner: portfolio segment.
Called only by PortfolioService and PnlService — never by bot/api directly.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.portfolio.models import (
    DividendRecord,
    Position,
    PositionDailySnapshot,
    PositionEdit,
    Trade,
    TradeType,
)


class PortfolioRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # Position
    # ------------------------------------------------------------------

    async def get_open_position(
        self, user_id: str, ticker: str, *, for_update: bool = False
    ) -> Position | None:
        """Return the open position for user+ticker, or None.

        ``for_update=True`` locks the row (``SELECT … FOR UPDATE``; no-op on SQLite) so two
        concurrent buys/sells of the same ticker serialise instead of overwriting each
        other's qty/avg_cost (D-01). Write paths in PortfolioService pass it.
        """
        stmt = (
            select(Position)
            .where(Position.user_id == user_id)
            .where(Position.ticker == ticker.upper())
            .where(Position.closed_at.is_(None))
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_position_by_id(self, position_id: int) -> Position | None:
        """Return a position by primary key."""
        stmt = select(Position).where(Position.id == position_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_open_positions(self, user_id: str) -> list[Position]:
        """Return all open positions for a user, ordered by ticker."""
        stmt = (
            select(Position)
            .where(Position.user_id == user_id)
            .where(Position.closed_at.is_(None))
            .order_by(Position.ticker)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def save_position(self, position: Position) -> None:
        self._session.add(position)
        await self._session.flush()

    # ------------------------------------------------------------------
    # Trade
    # ------------------------------------------------------------------

    async def save_trade(self, trade: Trade) -> None:
        self._session.add(trade)
        await self._session.flush()

    async def get_trade_by_id(self, trade_id: int) -> Trade | None:
        """Return a trade by primary key."""
        stmt = select(Trade).where(Trade.id == trade_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_buy_trades(self, position_id: int) -> list[Trade]:
        """Return all BUY trades for a position, ordered by traded_at asc.

        Used by correct_trade() to recalculate VWAP avg_cost.
        """
        stmt = (
            select(Trade)
            .where(Trade.position_id == position_id)
            .where(Trade.trade_type == TradeType.BUY)
            .order_by(Trade.traded_at.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_trades(
        self,
        user_id: str,
        ticker: str | None = None,
        trade_type: TradeType | None = None,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[Trade]:
        """Return trade history for a user, newest first."""
        stmt = (
            select(Trade)
            .where(Trade.user_id == user_id)
            .order_by(Trade.traded_at.desc())
            .limit(limit)
        )
        if ticker:
            stmt = stmt.where(Trade.ticker == ticker.upper())
        if trade_type:
            stmt = stmt.where(Trade.trade_type == trade_type)
        if since:
            stmt = stmt.where(Trade.traded_at >= since)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_trades_chronological(self, user_id: str, *, limit: int) -> list[Trade]:
        """All stock trades of a user, oldest first (traded_at, id) — FIFO round trips."""
        stmt = (
            select(Trade)
            .where(Trade.user_id == user_id)
            .order_by(Trade.traded_at.asc(), Trade.id.asc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_sell_trades(
        self,
        user_id: str,
        ticker: str | None = None,
        since: datetime | None = None,
    ) -> list[Trade]:
        """Return SELL trades only — used by PnlService for realized summary.

        Limit is intentionally high (10_000) to cover full lifetime trade history
        for get_realized_summary(). Retail investors rarely exceed this.
        """
        return await self.list_trades(
            user_id, ticker=ticker, trade_type=TradeType.SELL, since=since, limit=10_000
        )

    # ------------------------------------------------------------------
    # DividendRecord
    # ------------------------------------------------------------------

    async def save_position_edit(self, edit: PositionEdit) -> None:
        """Persist a PositionEdit audit record (flushes; caller commits)."""
        self._session.add(edit)
        await self._session.flush()

    async def list_position_edits(
        self,
        user_id: str,
        ticker: str | None = None,
        limit: int = 100,
    ) -> list[PositionEdit]:
        """Return position edit audit records, most recent first."""
        stmt = (
            select(PositionEdit)
            .where(PositionEdit.user_id == user_id)
            .order_by(PositionEdit.edited_at.desc())
            .limit(limit)
        )
        if ticker:
            stmt = stmt.where(PositionEdit.ticker == ticker.upper())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def save_dividend(self, record: DividendRecord) -> None:
        self._session.add(record)
        await self._session.flush()

    async def list_dividends(
        self,
        user_id: str,
        ticker: str | None = None,
        limit: int = 50,
    ) -> list[DividendRecord]:
        """Return dividend records for a user, newest first."""
        stmt = (
            select(DividendRecord)
            .where(DividendRecord.user_id == user_id)
            .order_by(DividendRecord.paid_at.desc())
            .limit(limit)
        )
        if ticker:
            stmt = stmt.where(DividendRecord.ticker == ticker.upper())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def has_snapshot_for_date(self, user_id: str, snapshot_date: date) -> bool:
        """True nếu đã có PositionDailySnapshot của user trong ngày (dùng cho catch-up EOD)."""
        stmt = (
            select(PositionDailySnapshot.id)
            .where(PositionDailySnapshot.user_id == user_id)
            .where(PositionDailySnapshot.snapshot_date == snapshot_date)
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def get_dividend_total(self, user_id: str, ticker: str | None = None) -> float:
        """Return sum of total_amount across all cash dividends for a user (optionally per ticker)."""
        from src.portfolio.models import DividendType

        stmt = (
            select(func.coalesce(func.sum(DividendRecord.total_amount), 0.0))
            .where(DividendRecord.user_id == user_id)
            .where(DividendRecord.dividend_type == DividendType.CASH)
        )
        if ticker:
            stmt = stmt.where(DividendRecord.ticker == ticker.upper())
        result = await self._session.execute(stmt)
        return float(result.scalar_one())
