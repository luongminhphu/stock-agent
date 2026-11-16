"""D-31 (portfolio) — P&L and the EOD snapshot use one bulk quote call; same results.

Each test runs the service twice on the same fixture: once with a quote service that
only has ``get_quote`` (the old per-position path, still the fallback) and once with
``get_bulk_quotes`` too, and asserts identical output plus no per-position calls.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.market.quote_service import Quote
from src.portfolio.eod_snapshot_service import EodSnapshotService
from src.portfolio.models import Position, PositionDailySnapshot
from src.portfolio.pnl_service import PnlService

USER = "d31_pf_user"

# price (last match), close (settled) — None close means "not captured yet".
PRICES: dict[str, tuple[float, float | None]] = {
    "HPG": (25_000.0, 24_800.0),
    "FPT": (120_000.0, None),
    "VCB": (60_000.0, 61_000.0),
}


def _quote(ticker: str) -> Quote:
    price, close = PRICES[ticker]
    return Quote(
        ticker=ticker,
        price=price,
        change=0.0,
        change_pct=0.0,
        volume=0,
        value=0.0,
        open=price,
        high=price,
        low=price,
        ref_price=price,
        ceiling=price * 1.07,
        floor=price * 0.93,
        timestamp=datetime.now(UTC),
        close=close,
    )


class _SingleOnly:
    def __init__(self) -> None:
        self.single_calls: list[str] = []

    def is_market_open(self) -> bool:
        return True

    async def get_quote(self, ticker: str) -> Quote:
        self.single_calls.append(ticker)
        if ticker not in PRICES:
            raise RuntimeError(f"no quote for {ticker}")
        return _quote(ticker)


class _WithBulk(_SingleOnly):
    def __init__(self) -> None:
        super().__init__()
        self.bulk_calls: list[list[str]] = []

    async def get_bulk_quotes(self, tickers: list[str]) -> list[Quote]:
        self.bulk_calls.append(list(tickers))
        return [_quote(t) for t in tickers if t in PRICES]


async def _positions(session: AsyncSession) -> None:
    session.add_all(
        [
            Position(user_id=USER, ticker="HPG", qty=1000, avg_cost=22_000.0),
            Position(user_id=USER, ticker="FPT", qty=200, avg_cost=130_000.0, thesis_id=None),
            Position(user_id=USER, ticker="VCB", qty=300, avg_cost=58_000.0),
            Position(user_id=USER, ticker="XYZ", qty=100, avg_cost=10_000.0),  # no quote
        ]
    )
    await session.flush()


def _pnl_view(result) -> tuple:
    rows = sorted(
        (p.ticker, p.current_price, p.unrealized_pnl, p.unrealized_pct, p.price_stale)
        for p in result.positions
    )
    return rows, sorted(result.errors)


async def test_pnl_bulk_matches_per_position(session: AsyncSession) -> None:
    await _positions(session)

    single = _SingleOnly()
    before = await PnlService(session, single).get_portfolio_pnl(USER)
    bulk = _WithBulk()
    after = await PnlService(session, bulk).get_portfolio_pnl(USER)

    assert _pnl_view(after) == _pnl_view(before)
    assert _pnl_view(after)[1] == ["XYZ"]
    assert len(bulk.bulk_calls) == 1
    # only the ticker missing from the bulk answer falls back to get_quote
    assert bulk.single_calls == ["XYZ"]


async def _snapshot_rows(session: AsyncSession) -> list[tuple]:
    rows = (
        await session.execute(
            select(PositionDailySnapshot).where(PositionDailySnapshot.user_id == USER)
        )
    ).scalars()
    return sorted(
        (
            r.ticker,
            r.snapshot_date,
            r.qty,
            r.avg_cost,
            r.close_price,
            r.cost_basis,
            r.market_value,
            r.unrealized_pnl,
            r.unrealized_pct,
        )
        for r in rows
    )


async def test_eod_snapshot_bulk_matches_per_position(session: AsyncSession) -> None:
    await _positions(session)

    single = _SingleOnly()
    res_before = await EodSnapshotService(session, single).record_eod_snapshot(USER)
    rows_before = await _snapshot_rows(session)

    # Re-run with bulk quotes: upsert hits the same (user, ticker, date) rows.
    bulk = _WithBulk()
    res_after = await EodSnapshotService(session, bulk).record_eod_snapshot(USER)
    rows_after = await _snapshot_rows(session)

    assert (
        (res_after.written, res_after.skipped, sorted(res_after.errors))
        == (
            res_before.written,
            res_before.skipped,
            sorted(res_before.errors),
        )
        == (3, 1, ["XYZ"])
    )
    assert rows_after == rows_before
    assert [r[0] for r in rows_after] == ["FPT", "HPG", "VCB"]
    # close = captured close when present, else last price
    assert {r[0]: r[4] for r in rows_after} == {"FPT": 120_000.0, "HPG": 24_800.0, "VCB": 61_000.0}
    assert len(bulk.bulk_calls) == 1 and bulk.single_calls == ["XYZ"]


async def test_eod_snapshot_upsert_updates_existing_rows(session: AsyncSession) -> None:
    await _positions(session)
    await EodSnapshotService(session, _WithBulk()).record_eod_snapshot(USER)

    hpg = (await session.execute(select(Position).where(Position.ticker == "HPG"))).scalar_one()
    hpg.qty = 1500
    await session.flush()
    await EodSnapshotService(session, _WithBulk()).record_eod_snapshot(USER)

    rows = {r[0]: r for r in await _snapshot_rows(session)}
    assert len(rows) == 3
    assert rows["HPG"][2] == 1500
    assert rows["HPG"][6] == 24_800.0 * 1500
