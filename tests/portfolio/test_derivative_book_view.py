"""A-26: DerivativePositionService.book_view owns marks + book totals (not the route)."""

from __future__ import annotations

import pytest

from src.market.derivatives import active_contracts
from src.market.ohlcv_service import _today_ict
from src.portfolio.derivative_service import (
    DerivativePositionService,
    mark_prices_from_contracts,
)


def test_mark_prices_keyed_by_code_and_krx_and_skip_missing_price():
    snap = {
        "contracts": [
            {"code": "VN30F2612", "krx": "41I1G2000", "price": 1305.0},
            {"code": "VN30F2701", "krx": "41I1H1000", "price": None},
        ]
    }
    assert mark_prices_from_contracts(snap) == {"VN30F2612": 1305.0, "41I1G2000": 1305.0}
    assert mark_prices_from_contracts({}) == {}


@pytest.mark.asyncio
async def test_book_view_marks_open_positions_and_sums(session):
    today = _today_ict()
    code = active_contracts(today)[0].code
    dps = DerivativePositionService(session)
    await dps.open("u1", code, "SHORT", 2, 1310.0, "hedge")
    closed = await dps.open("u1", code, "LONG", 1, 1290.0)
    await dps.close("u1", closed.id, 1300.0)
    calls = 0

    async def load() -> dict:
        nonlocal calls
        calls += 1
        return {"contracts": [{"code": code, "krx": "X", "price": 1305.0}]}

    book = await dps.book_view("u1", include_closed=True, today=today, load_contracts=load)

    assert calls == 1
    open_row = next(r for r in book["positions"] if r["closed_at"] is None)
    assert open_row["mark_price"] == 1305.0
    assert book["open_unrealized_pnl"] == 1_000_000  # 5 pts x 100k x 2
    assert book["open_margin"] > 0
    assert book["realized_pnl"] == 1_000_000  # 10 pts x 100k x 1


@pytest.mark.asyncio
async def test_book_view_without_open_positions_skips_price_load(session):
    async def load() -> dict:
        raise AssertionError("must not load prices")

    book = await DerivativePositionService(session).book_view(
        "u1", include_closed=False, today=_today_ict(), load_contracts=load
    )
    assert book == {
        "positions": [],
        "open_unrealized_pnl": 0,
        "open_margin": 0,
        "realized_pnl": 0,
    }


@pytest.mark.asyncio
async def test_book_view_price_failure_still_returns_unmarked_positions(session):
    today = _today_ict()
    dps = DerivativePositionService(session)
    await dps.open("u1", active_contracts(today)[0].code, "LONG", 1, 1300.0)

    async def load() -> dict:
        raise RuntimeError("board down")

    book = await dps.book_view("u1", include_closed=False, today=today, load_contracts=load)
    [row] = book["positions"]
    assert row["mark_price"] is None and row["unrealized_pnl"] is None
    assert book["open_unrealized_pnl"] == 0
