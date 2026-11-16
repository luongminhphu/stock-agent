"""PortfolioService — write-side lifecycle for Position, Trade, and DividendRecord.

Owner: portfolio segment.

Responsibilities:
  - buy()              — open new or add to existing position, record Trade(BUY)
  - sell()             — reduce or close position, record Trade(SELL) with realized P&L
  - correct_trade()    — fix price of a BUY trade and recalculate position avg_cost (VWAP)
  - record_dividend()  — record a cash or stock dividend received for a ticker
  - list_open()        — return all open positions for a user
  - link_thesis()      — backfill thesis_id on an open position (validated)

Does NOT calculate P&L for display — that is PnlService (read concern).
Does NOT send Discord notifications — bot/adapter concern.

Partial sell:
  sell(qty < position.qty) reduces qty, keeps position open.
  sell(qty == position.qty) sets closed_at, position is fully closed.
  sell(qty > position.qty) raises InsufficientQtyError.

correct_trade():
  Only BUY trades can be corrected (SELL realized P&L is already settled).
  Recalculates position.avg_cost as VWAP from all BUY trades after correction.

record_dividend():
  Accepts cash (VND/share) or stock (ratio, e.g. 0.10 = 10%) dividends.
  Looks up open position to link position_id — position_id is nullable if
  ticker no longer has an open position (allowed for backdated entries).
  total_amount = qty * dividend_per_share (meaningful for cash; informational for stock).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.config import get_settings
from src.platform.logging import get_logger
from src.portfolio.models import DividendRecord, DividendType, Position, Trade, TradeType
from src.portfolio.ports import ThesisLookup, default_thesis_lookup
from src.portfolio.repository import PortfolioRepository

logger = get_logger(__name__)

# Positions with qty below this threshold are treated as fully closed.
_QTY_ZERO_EPSILON = 1e-9


class InsufficientQtyError(Exception):
    """Raised when sell qty exceeds current position qty."""


class PositionNotFoundError(Exception):
    """Raised when no open position exists for the given ticker."""


class TradeNotFoundError(Exception):
    """Raised when trade_id does not exist or does not belong to user."""


class InvalidOperationError(Exception):
    """Raised when the requested operation is not valid for the trade/position state."""


# ---------------------------------------------------------------------------
# link_thesis — thesis lookup port + typed errors
# ---------------------------------------------------------------------------
# portfolio must not import thesis (portfolio-independent): the caller injects a
# lookup that returns the few thesis fields the link rules need.


@dataclass(frozen=True)
class ThesisRef:
    """Minimal view of a thesis, as returned by the injected lookup."""

    id: int
    user_id: str
    ticker: str
    title: str | None = None


ThesisRefLookup = Callable[[int], Awaitable[ThesisRef | None]]


class ThesisAlreadyLinkedError(Exception):
    """The open position is already linked to a different thesis."""

    def __init__(self, current_thesis_id: int) -> None:
        super().__init__(f"position already linked to thesis {current_thesis_id}")
        self.current_thesis_id = current_thesis_id


class LinkedThesisNotFoundError(Exception):
    """The thesis to link does not exist."""


class ThesisNotOwnedError(Exception):
    """The thesis to link belongs to another user."""


class ThesisTickerMismatchError(Exception):
    """The thesis to link is for a different ticker than the position."""

    def __init__(self, thesis_ticker: str) -> None:
        super().__init__(f"thesis is for {thesis_ticker}")
        self.thesis_ticker = thesis_ticker


@dataclass(frozen=True)
class StockSplitOutcome:
    """Result of a stock dividend / split adjustment, with before/after values."""

    position: Position
    trade: Trade
    old_qty: float
    old_avg_cost: float

    @property
    def bonus_qty(self) -> float:
        return self.position.qty - self.old_qty


class PortfolioService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        trade_fee_pct: float | None = None,
        sell_tax_pct: float | None = None,
        thesis_lookup: ThesisLookup | None = None,
    ) -> None:
        self._session = session
        self._repo = PortfolioRepository(session)
        # None → resolved from platform.bootstrap at call time (portfolio.ports).
        self._thesis_lookup = thesis_lookup
        # Wave 1: VN trading costs. Default from settings; injectable in tests.
        _s = get_settings()
        self._trade_fee_pct = trade_fee_pct if trade_fee_pct is not None else _s.trade_fee_pct
        self._sell_tax_pct = sell_tax_pct if sell_tax_pct is not None else _s.sell_tax_pct

    # ------------------------------------------------------------------
    # Buy
    # ------------------------------------------------------------------

    async def buy(
        self,
        user_id: str,
        ticker: str,
        qty: float,
        price: float,
        thesis_id: int | None = None,
        note: str | None = None,
        sector: str | None = None,
    ) -> tuple[Position, Trade]:
        """Open a new position or add to an existing one.

        avg_cost is recalculated as volume-weighted average:
            new_avg = (old_qty * old_avg + qty * price) / (old_qty + qty)

        sector is an optional free-text label (e.g. "tài chính",
        "nguyên vật liệu"). Stored on Position for use by
        ContextBuilder._fetch_portfolio_bias(). Omit to leave unchanged
        on an existing position, or NULL on a new one.

        After saving the trade, if thesis_id is provided, backfills
        thesis.actual_entry_price on the first buy only (guards None check
        so avg-down trades do not overwrite the original entry price).

        Raises:
            ValueError: qty or price is not positive.

        Returns:
            (position, trade) — both flushed to DB, caller must commit.
        """
        if qty <= 0:
            raise ValueError(f"qty phải lớn hơn 0, nhận được: {qty}")
        if price <= 0:
            raise ValueError(f"price phải lớn hơn 0, nhận được: {price}")

        ticker = ticker.upper()
        position = await self._repo.get_open_position(user_id, ticker, for_update=True)

        # Wave 1: buy fee is folded into cost basis so that realized PnL
        # (sell) and unrealized PnL (pnl_service) are net of acquisition
        # cost. effective_price = price * (1 + fee_pct).
        effective_price = price * (1 + self._trade_fee_pct)

        if position is None:
            position = Position(
                user_id=user_id,
                ticker=ticker,
                qty=qty,
                avg_cost=effective_price,
                sector=sector,
                thesis_id=thesis_id,
                note=note,
                opened_at=datetime.now(UTC),
            )
        else:
            # Recalculate VWAP avg_cost (net of buy fees on both legs)
            total_cost = position.qty * position.avg_cost + qty * effective_price
            position.qty += qty
            position.avg_cost = total_cost / position.qty
            if thesis_id is not None:
                position.thesis_id = thesis_id
            if sector is not None:
                position.sector = sector

        await self._repo.save_position(position)

        trade = Trade(
            user_id=user_id,
            ticker=ticker,
            position_id=position.id,
            trade_type=TradeType.BUY,
            qty=qty,
            price=price,
            realized_pnl=None,
            note=note,
            traded_at=datetime.now(UTC),
        )
        await self._repo.save_trade(trade)

        # Backfill actual_entry_price on the linked thesis (first buy only).
        await self._backfill_thesis_entry(thesis_id=thesis_id, actual_price=price, user_id=user_id)

        logger.info(
            "portfolio.bought",
            user_id=user_id,
            ticker=ticker,
            qty=qty,
            price=price,
            new_avg_cost=position.avg_cost,
            new_qty=position.qty,
            sector=sector,
            thesis_id=thesis_id,
        )
        return position, trade

    async def _backfill_thesis_entry(
        self,
        thesis_id: int | None,
        actual_price: float,
        user_id: str,
    ) -> None:
        """Set thesis.actual_entry_price on the first BUY execution.

        Only writes when:
          - thesis_id is not None
          - thesis belongs to user_id
          - thesis.actual_entry_price is currently None (first buy guard)

        The thesis write goes through the injected ThesisLookup port
        (portfolio must not import thesis); it uses this service's session,
        so it commits or rolls back together with the trade.
        """
        if thesis_id is None:
            return

        lookup = self._thesis_lookup or default_thesis_lookup()
        await lookup.record_actual_entry_price(
            self._session,
            thesis_id=thesis_id,
            user_id=user_id,
            actual_price=actual_price,
        )

    # ------------------------------------------------------------------
    # Sell
    # ------------------------------------------------------------------

    async def sell(
        self,
        user_id: str,
        ticker: str,
        qty: float,
        price: float,
        note: str | None = None,
    ) -> tuple[Position, Trade]:
        """Reduce or close an open position.

        realized_pnl = (price - avg_cost) * qty

        Raises:
            ValueError:            qty or price is not positive.
            PositionNotFoundError: No open position for this ticker.
            InsufficientQtyError:  sell qty > current position qty.

        Returns:
            (position, trade) — position may be closed (closed_at set).
        """
        if qty <= 0:
            raise ValueError(f"qty phải lớn hơn 0, nhận được: {qty}")
        if price <= 0:
            raise ValueError(f"price phải lớn hơn 0, nhận được: {price}")

        ticker = ticker.upper()
        position = await self._repo.get_open_position(user_id, ticker, for_update=True)

        if position is None:
            raise PositionNotFoundError(f"No open position for {ticker}")

        if qty > position.qty:
            raise InsufficientQtyError(f"Cannot sell {qty} of {ticker} — only {position.qty} held")

        # Wave 1: net proceeds — sell fee + 0.1% sell tax deducted from
        # realized PnL so the number matches what the broker statement shows.
        realized_pnl = (price - position.avg_cost) * qty
        sell_costs = price * qty * (self._trade_fee_pct + self._sell_tax_pct)
        realized_pnl -= sell_costs
        position.realized_pnl += realized_pnl
        position.qty -= qty

        if position.qty <= _QTY_ZERO_EPSILON:
            position.qty = 0.0
            position.closed_at = datetime.now(UTC)

        await self._repo.save_position(position)

        trade = Trade(
            user_id=user_id,
            ticker=ticker,
            position_id=position.id,
            trade_type=TradeType.SELL,
            qty=qty,
            price=price,
            realized_pnl=realized_pnl,
            note=note,
            traded_at=datetime.now(UTC),
        )
        await self._repo.save_trade(trade)

        logger.info(
            "portfolio.sold",
            user_id=user_id,
            ticker=ticker,
            qty=qty,
            price=price,
            realized_pnl=realized_pnl,
            position_closed=position.closed_at is not None,
        )
        return position, trade

    # ------------------------------------------------------------------
    # Correct trade
    # ------------------------------------------------------------------

    async def correct_trade(
        self,
        user_id: str,
        trade_id: int,
        new_price: float,
    ) -> tuple[Position, Trade]:
        """Correct the price of a BUY trade and recalculate position avg_cost.

        Only BUY trades on open positions can be corrected.
        SELL trades are excluded because realized_pnl has already been settled
        and changing the sell price retroactively would distort accounting.

        Process:
          1. Load trade — verify ownership and trade_type == BUY.
          2. Verify the parent position is still open (closed_at is None).
          3. Update trade.price = new_price.
          4. Reload all BUY trades for the position and recalculate VWAP avg_cost.
          5. Save both trade and position.

        Raises:
            ValueError:            new_price is not positive.
            TradeNotFoundError:    trade_id not found or belongs to another user.
            InvalidOperationError: trade is not BUY, or position is already closed.

        Returns:
            (position, trade) — both flushed, caller must commit.
        """
        if new_price <= 0:
            raise ValueError(f"new_price phải lớn hơn 0, nhận được: {new_price}")

        trade = await self._repo.get_trade_by_id(trade_id)

        if trade is None or trade.user_id != user_id:
            raise TradeNotFoundError(f"Trade #{trade_id} not found.")

        if trade.trade_type != TradeType.BUY:
            raise InvalidOperationError(
                "Chỉ có thể sửa BUY trade. "
                "SELL trade đã được hạch toán realized P&L và không thể chỉnh sửa."
            )

        position = await self._repo.get_position_by_id(trade.position_id)
        if position is None or position.closed_at is not None:
            raise InvalidOperationError(
                f"Position #{trade.position_id} đã đóng — không thể sửa trade thuộc Position đã đóng."
            )

        old_price = trade.price
        trade.price = new_price
        await self._repo.save_trade(trade)

        buy_trades = await self._repo.list_buy_trades(position.id)
        total_cost = sum(t.price * t.qty for t in buy_trades)
        total_qty = sum(t.qty for t in buy_trades)
        position.avg_cost = total_cost / total_qty if total_qty > 0 else new_price
        await self._repo.save_position(position)

        logger.info(
            "portfolio.trade_corrected",
            user_id=user_id,
            trade_id=trade_id,
            ticker=trade.ticker,
            old_price=old_price,
            new_price=new_price,
            new_avg_cost=position.avg_cost,
        )
        return position, trade

    # ------------------------------------------------------------------
    # Stock split / stock dividend adjustment
    # ------------------------------------------------------------------

    async def apply_stock_split(
        self,
        user_id: str,
        ticker: str,
        ratio: float,
        reason: str = "split",
        note: str | None = None,
    ) -> tuple[Position, Trade]:
        """Apply a stock dividend / split; see ``adjust_for_stock_event``."""
        outcome = await self.adjust_for_stock_event(user_id, ticker, ratio, reason, note)
        return outcome.position, outcome.trade

    async def adjust_for_stock_event(
        self,
        user_id: str,
        ticker: str,
        ratio: float,
        reason: str = "split",
        note: str | None = None,
    ) -> StockSplitOutcome:
        """Apply a stock dividend / split: qty × (1 + ratio), avg_cost ÷ (1 + ratio).

        Cost-preserving: total cost basis (qty × avg_cost) không đổi — investor
        không giàu hơn hay nghèo đi sau sự kiện, chỉ có số lượng và giá vốn
        danh nghĩa thay đổi. Nếu không điều chỉnh, avg_cost cũ sẽ làm sai
        unrealized P&L, sizing, và stop-breach check sau ngày chốt quyền.

        VD: giữ 1,000 HPG avg 25,000 → chia cổ tức 15% → qty 1,150,
        avg_cost 21,739. Tổng vốn 25,000,000 không đổi.

        Audit trail: Trade(ADJUST, qty=bonus_shares, price=0, realized_pnl=None).
        reason: "stock_dividend" (thưởng cổ phiếu) | "split" (chia tách).
        Với stock_dividend, ghi kèm DividendRecord(STOCK) để dividend history
        phản ánh đúng sự kiện.

        Raises:
            ValueError: ratio <= 0.
            PositionNotFoundError: không có vị thế mở cho ticker.

        Returns:
            StockSplitOutcome (position, adjust trade, qty/avg_cost before the event)
            — flushed, caller must commit.
        """
        if ratio <= 0:
            raise ValueError(f"ratio phải lớn hơn 0, nhận được: {ratio}")
        if reason not in ("stock_dividend", "split"):
            raise ValueError(f"reason phải là 'stock_dividend' hoặc 'split', nhận được: {reason}")

        ticker = ticker.upper()
        position = await self._repo.get_open_position(user_id, ticker, for_update=True)
        if position is None:
            raise PositionNotFoundError(f"No open position for {ticker}")

        old_qty = position.qty
        old_avg = position.avg_cost
        bonus_qty = old_qty * ratio
        position.qty = old_qty + bonus_qty
        position.avg_cost = old_avg / (1 + ratio)
        await self._repo.save_position(position)

        auto_note = (
            f"{'Stock dividend' if reason == 'stock_dividend' else 'Stock split'} "
            f"{ratio:.0%}: {old_qty:,.0f} → {position.qty:,.0f} cp, "
            f"Avg cost {old_avg:,.0f} → {position.avg_cost:,.0f}"
        )
        trade = Trade(
            user_id=user_id,
            ticker=ticker,
            position_id=position.id,
            trade_type=TradeType.ADJUST,
            qty=bonus_qty,
            price=0.0,  # không phải giao dịch tiền — price=0 để không nhiễu VWAP
            realized_pnl=None,
            note=f"{auto_note}{(' — ' + note) if note else ''}",
            traded_at=datetime.now(UTC),
        )
        await self._repo.save_trade(trade)

        if reason == "stock_dividend":
            dividend = DividendRecord(
                user_id=user_id,
                ticker=ticker,
                position_id=position.id,
                qty=old_qty,
                dividend_per_share=ratio,  # tỷ lệ, VD 0.15 = 15%
                total_amount=bonus_qty,  # số cp thưởng nhận được
                dividend_type=DividendType.STOCK,
                note=note,
                paid_at=datetime.now(UTC),
            )
            await self._repo.save_dividend(dividend)

        logger.info(
            "portfolio.stock_split_applied",
            user_id=user_id,
            ticker=ticker,
            reason=reason,
            ratio=ratio,
            old_qty=old_qty,
            new_qty=position.qty,
            old_avg_cost=old_avg,
            new_avg_cost=position.avg_cost,
        )
        return StockSplitOutcome(
            position=position, trade=trade, old_qty=old_qty, old_avg_cost=old_avg
        )

    # ------------------------------------------------------------------
    # Direct position edit (manual correction)
    # ------------------------------------------------------------------

    async def edit_position(
        self,
        user_id: str,
        ticker: str,
        qty: float | None = None,
        avg_cost: float | None = None,
        locked_qty: float | None = None,
        locked_reason: str | None = None,
        locked_until: date | None = None,
    ) -> Position:
        """Sua truc tiep qty / gia von / lock cua vi the dang mo.

        Dung cho: nhap sai luc dau, sync voi tai khoan chung khoan that,
        danh dau ESOP/phat hanh them khong ban duoc (Wave 9.1), hoac dieu
        chinh tay ngoai luong buy/sell/adjust chuan.

        Khac voi apply_stock_split(): o day nguoi dung tu chiu trach nhiem
        ve tinh dung dan cua cac gia tri moi — he thong khong kiem
        cost-preserving, khong ghi Trade record, khong tinh realized P&L.

        Args:
            qty:           so luong moi (None = giu nguyen). Phai > 0.
            avg_cost:      gia von moi (None = giu nguyen). Phai > 0.
            locked_qty:    so cp KHONG ban duoc (None = giu nguyen).
                           Trong khoang [0, qty hieu luc sau khi sua].
                           0 = mo khoa toan bo — tu clear locked_reason/until.
            locked_reason: esop | private_placement | pending_settlement |
                           pledged | odd_lot | core_hold | free text ngan
                           (None = giu nguyen). Normalize: strip + lower.
            locked_until:  ngay du kien mo khoa (None = giu nguyen).
                           Chi y nghia khi locked_qty > 0.

        Raises:
            ValueError: khong co truong nao duoc sua; qty/avg_cost <= 0;
                        locked_qty am hoac vuot qua qty hieu luc (tinh ca
                        qty moi trong cung lenh edit).
            PositionNotFoundError: khong co vi the mo cho ticker.

        Returns:
            Position da update (flushed; caller must commit).
        """
        if (
            qty is None
            and avg_cost is None
            and locked_qty is None
            and locked_reason is None
            and locked_until is None
        ):
            raise ValueError(
                "Phai truyen it nhat mot trong qty, avg_cost, locked_qty, "
                "locked_reason, locked_until"
            )
        if qty is not None and qty <= 0:
            raise ValueError(f"qty phai lon hon 0, nhan duoc: {qty}")
        if avg_cost is not None and avg_cost <= 0:
            raise ValueError(f"avg_cost phai lon hon 0, nhan duoc: {avg_cost}")
        if locked_qty is not None and locked_qty < 0:
            raise ValueError(f"locked_qty phai >= 0, nhan duoc: {locked_qty}")

        if locked_reason is not None:
            locked_reason = locked_reason.strip().lower() or None
            if locked_reason is not None and len(locked_reason) > 64:
                raise ValueError("locked_reason toi da 64 ky tu")

        ticker = ticker.upper()
        position = await self._repo.get_open_position(user_id, ticker, for_update=True)
        if position is None:
            raise PositionNotFoundError(f"No open position for {ticker}")

        # Validate locked_qty chong lai qty HIEU LUC (ke ca khi qty cung duoc
        # sua trong cung mot lenh edit) — chan case locked > so cp dang nam.
        effective_qty = qty if qty is not None else position.qty
        if locked_qty is not None and locked_qty > effective_qty:
            raise ValueError(f"locked_qty ({locked_qty}) khong the lon hon qty ({effective_qty})")

        old_qty, old_avg = position.qty, position.avg_cost
        old_locked_qty = position.locked_qty
        old_locked_reason = position.locked_reason
        old_locked_until = position.locked_until

        if qty is not None:
            position.qty = qty
        if avg_cost is not None:
            position.avg_cost = avg_cost
        if locked_qty is not None:
            position.locked_qty = locked_qty
        if locked_reason is not None or locked_qty == 0:
            # locked_qty == 0 (mo khoa toan bo) => xoa reason/until ve sach
            position.locked_reason = None if locked_qty == 0 else locked_reason
        if locked_until is not None or locked_qty == 0:
            position.locked_until = None if locked_qty == 0 else locked_until
        await self._repo.save_position(position)

        # Audit trail: PositionEdit luu ca gia tri cu lan moi de truy vet.
        # GET /portfolio/trades merge records nay vao timeline cung trades.
        # Wave 9.1: locked_* chi ghi old/new khi lenh edit dung toi lock
        # (it nhat 1 trong 3 locked_* duoc truyen) — edit qty/avg thuan thi
        # de NULL. Ngu nghia: NULL = "edit do khong dung toi lock", khong
        # phai "lock da bi xoa".
        from src.portfolio.models import PositionEdit

        lock_touched = (
            locked_qty is not None or locked_reason is not None or locked_until is not None
        )
        await self._repo.save_position_edit(
            PositionEdit(
                user_id=user_id,
                ticker=ticker,
                position_id=position.id,
                old_qty=old_qty,
                new_qty=position.qty,
                old_avg_cost=old_avg,
                new_avg_cost=position.avg_cost,
                old_locked_qty=old_locked_qty if lock_touched else None,
                new_locked_qty=position.locked_qty if lock_touched else None,
                old_locked_reason=old_locked_reason if lock_touched else None,
                new_locked_reason=position.locked_reason if lock_touched else None,
                old_locked_until=old_locked_until if lock_touched else None,
                new_locked_until=position.locked_until if lock_touched else None,
                edited_at=datetime.now(UTC),
            )
        )

        logger.info(
            "portfolio.position_edited",
            user_id=user_id,
            ticker=ticker,
            old_qty=old_qty,
            new_qty=position.qty,
            old_avg_cost=old_avg,
            new_avg_cost=position.avg_cost,
            old_locked_qty=old_locked_qty if lock_touched else None,
            new_locked_qty=position.locked_qty if lock_touched else None,
        )
        return position

    # ------------------------------------------------------------------
    # Dividend
    # ------------------------------------------------------------------

    async def record_dividend(
        self,
        user_id: str,
        ticker: str,
        qty: float,
        dividend_per_share: float,
        dividend_type: DividendType = DividendType.CASH,
        ex_date: datetime | None = None,
        note: str | None = None,
    ) -> DividendRecord:
        """Record a dividend received for a ticker.

        total_amount = qty * dividend_per_share.
        For cash dividends: dividend_per_share is VND per share.
        For stock dividends: dividend_per_share is the ratio (e.g. 0.10 = 10%).

        Automatically links to the open position if one exists.
        position_id is nullable — recording against a closed position is allowed.

        Raises:
            ValueError: qty or dividend_per_share is not positive.

        Returns:
            DividendRecord — flushed to DB, caller must commit.
        """
        if qty <= 0:
            raise ValueError(f"qty phải lớn hơn 0, nhận được: {qty}")
        if dividend_per_share <= 0:
            raise ValueError(f"dividend_per_share phải lớn hơn 0, nhận được: {dividend_per_share}")

        ticker = ticker.upper()
        position = await self._repo.get_open_position(user_id, ticker, for_update=True)
        position_id = position.id if position is not None else None
        total_amount = qty * dividend_per_share

        record = DividendRecord(
            user_id=user_id,
            ticker=ticker,
            position_id=position_id,
            qty=qty,
            dividend_per_share=dividend_per_share,
            total_amount=total_amount,
            dividend_type=dividend_type,
            ex_date=ex_date,
            note=note,
            paid_at=datetime.now(UTC),
        )
        await self._repo.save_dividend(record)

        logger.info(
            "portfolio.dividend_recorded",
            user_id=user_id,
            ticker=ticker,
            qty=qty,
            dividend_per_share=dividend_per_share,
            dividend_type=dividend_type.value,
            total_amount=total_amount,
            position_id=position_id,
        )
        return record

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def list_open(self, user_id: str) -> list[Position]:
        """Return all open positions, ordered by ticker."""
        return await self._repo.list_open_positions(user_id)

    # ------------------------------------------------------------------
    # Link thesis (backfill)
    # ------------------------------------------------------------------

    async def link_thesis(
        self,
        user_id: str,
        ticker: str,
        thesis_id: int,
        *,
        thesis_lookup: ThesisRefLookup,
    ) -> ThesisRef:
        """Backfill ``thesis_id`` on the user's open position for ``ticker``.

        Checks, in order:
          - an open position exists                    → PositionNotFoundError
          - it is not linked to a different thesis     → ThesisAlreadyLinkedError
          - the thesis exists                          → LinkedThesisNotFoundError
          - it belongs to ``user_id``                  → ThesisNotOwnedError
          - its ticker matches the position            → ThesisTickerMismatchError

        Returns the linked thesis. Flushed; caller must commit.
        """
        ticker_clean = ticker.upper().strip()
        position = await self._repo.get_open_position(user_id, ticker_clean)
        if position is None:
            raise PositionNotFoundError(ticker_clean)

        if position.thesis_id is not None and position.thesis_id != thesis_id:
            raise ThesisAlreadyLinkedError(position.thesis_id)

        thesis = await thesis_lookup(thesis_id)
        if thesis is None:
            raise LinkedThesisNotFoundError(thesis_id)
        if thesis.user_id != user_id:
            raise ThesisNotOwnedError(thesis_id)
        if thesis.ticker.upper() != ticker_clean:
            raise ThesisTickerMismatchError(thesis.ticker)

        position.thesis_id = thesis_id
        await self._repo.save_position(position)
        return thesis
