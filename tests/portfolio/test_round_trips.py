"""portfolio.round_trips — FIFO pairing of real trades into closed round trips (hand-computed)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.portfolio.round_trips import Fill, RoundTripService, ict_day, pair_round_trips
from src.portfolio.service import PortfolioService

FEE, TAX = 0.0025, 0.001


def D(day: int) -> date:
    return date(2026, 1, day)


def buy(qty: float, price: float, day: int, ticker: str = "FPT") -> Fill:
    return Fill(ticker, "buy", qty, price, D(day), 1)


def sell(qty: float, price: float, day: int, ticker: str = "FPT") -> Fill:
    return Fill(ticker, "sell", qty, price, D(day), 1)


def test_single_lot_full_close_with_fees() -> None:
    # buy 1000 @ 10,000: fee 25,000. sell 1000 @ 11,000: fee+tax 0.35% = 38,500.
    trips = pair_round_trips(
        [buy(1000, 10_000, 2), sell(1000, 11_000, 12)], trade_fee_pct=FEE, sell_tax_pct=TAX
    )
    [t] = trips.closed
    assert (t.entry_date, t.exit_date, t.holding_days) == (D(2), D(12), 10)
    assert (t.entry_price, t.exit_price, t.qty) == (10_000, 11_000, 1000)
    assert t.fees == pytest.approx(63_500)
    assert t.pnl == pytest.approx(1_000_000 - 63_500)
    assert trips.unmatched_sell_qty == 0 and trips.open_lots == 0


def test_sell_spans_two_lots_and_splits_the_second() -> None:
    # Lot A 1000 @ 10,000 (fee 25,000); lot B 500 @ 12,000 (fee 15,000).
    # Sell 1200 @ 13,000 → A fully (1000) + 200 of B.
    #   A: sell cost 13,000*1000*0.0035 = 45,500 → fees 70,500; pnl 3,000,000 − 70,500.
    #   B part: buy fee 15,000*200/500 = 6,000; sell cost 9,100 → fees 15,100; pnl 200,000 − 15,100.
    # Sell 300 @ 11,000 later → rest of B: buy fee 9,000; sell cost 11,550 → fees 20,550;
    #   pnl −300,000 − 20,550.
    trips = pair_round_trips(
        [buy(1000, 10_000, 1), buy(500, 12_000, 5), sell(1200, 13_000, 10), sell(300, 11_000, 20)],
        trade_fee_pct=FEE,
        sell_tax_pct=TAX,
    )
    a, b1, b2 = trips.closed
    assert (a.entry_date, a.qty, a.entry_price) == (D(1), 1000, 10_000)
    assert a.fees == pytest.approx(70_500) and a.pnl == pytest.approx(2_929_500)
    assert (b1.entry_date, b1.exit_date, b1.qty) == (D(5), D(10), 200)
    assert b1.fees == pytest.approx(15_100) and b1.pnl == pytest.approx(184_900)
    assert (b2.entry_date, b2.exit_date, b2.qty) == (D(5), D(20), 300)
    assert b2.fees == pytest.approx(20_550) and b2.pnl == pytest.approx(-320_550)
    assert trips.open_lots == 0


def test_fifo_total_equals_average_cost_total_after_full_close() -> None:
    # Same trades with PortfolioService's average-cost formula:
    # avg = (1000*10,025 + 500*12,030)/1500; realized = Σ (p − avg)*q − p*q*0.35%.
    fills = [
        buy(1000, 10_000, 1),
        buy(500, 12_000, 5),
        sell(1200, 13_000, 10),
        sell(300, 11_000, 20),
    ]
    avg = (1000 * 10_000 * (1 + FEE) + 500 * 12_000 * (1 + FEE)) / 1500
    realized = sum((p - avg) * q - p * q * (FEE + TAX) for q, p in ((1200, 13_000), (300, 11_000)))
    trips = pair_round_trips(fills, trade_fee_pct=FEE, sell_tax_pct=TAX)
    assert sum(t.pnl for t in trips.closed) == pytest.approx(realized)


def test_split_adjusts_open_lots_cost_preserving() -> None:
    # 1000 @ 20,000 then 50% stock dividend (ADJUST qty=500) → 1500 @ 13,333.33.
    # Sell 1500 @ 15,000, no fees: pnl = (15,000 − 13,333.33)*1500 = 2,500,000.
    trips = pair_round_trips(
        [buy(1000, 20_000, 1), Fill("FPT", "adjust", 500, 0.0, D(8), 1), sell(1500, 15_000, 15)],
        trade_fee_pct=0,
        sell_tax_pct=0,
    )
    [t] = trips.closed
    assert t.qty == pytest.approx(1500)
    assert t.entry_price == pytest.approx(20_000 / 1.5)
    assert t.entry_date == D(1)
    assert t.pnl == pytest.approx(2_500_000)


def test_split_keeps_buy_fee_and_lot_order() -> None:
    # Lots 100 @ 30,000 (fee 7,500) and 100 @ 36,000 (fee 9,000); 2:1 split (bonus 200).
    # Lots → 200 @ 15,000 and 200 @ 18,000. Sell 300 @ 20,000:
    #   lot 1: 200, fees 7,500 + 20,000*200*0.0035 = 21,500; pnl 1,000,000 − 21,500.
    #   lot 2: 100, fees 4,500 + 7,000 = 11,500; pnl 200,000 − 11,500.
    trips = pair_round_trips(
        [
            buy(100, 30_000, 1),
            buy(100, 36_000, 2),
            Fill("FPT", "adjust", 200, 0.0, D(3), 1),
            sell(300, 20_000, 9),
        ],
        trade_fee_pct=FEE,
        sell_tax_pct=TAX,
    )
    first, second = trips.closed
    assert (first.qty, first.entry_price) == (pytest.approx(200), pytest.approx(15_000))
    assert first.pnl == pytest.approx(978_500)
    assert (second.qty, second.entry_price) == (pytest.approx(100), pytest.approx(18_000))
    assert second.pnl == pytest.approx(188_500)
    assert trips.open_lots == 1


def test_tickers_and_positions_are_paired_separately() -> None:
    trips = pair_round_trips(
        [
            buy(100, 50_000, 1, "HPG"),
            buy(100, 80_000, 1, "FPT"),
            sell(100, 90_000, 4, "FPT"),
            Fill("HPG", "buy", 100, 20_000, D(6), 2),  # a later position of the same ticker
            Fill("HPG", "sell", 100, 25_000, D(7), 2),
        ],
        trade_fee_pct=0,
        sell_tax_pct=0,
    )
    assert [(t.ticker, t.entry_price) for t in trips.closed] == [("FPT", 80_000), ("HPG", 20_000)]
    assert trips.open_lots == 1  # HPG position 1 still open


def test_sell_without_lot_is_counted_not_paired() -> None:
    trips = pair_round_trips(
        [buy(100, 10_000, 1), sell(150, 12_000, 2)], trade_fee_pct=0, sell_tax_pct=0
    )
    [t] = trips.closed
    assert t.qty == 100
    assert trips.unmatched_sell_qty == pytest.approx(50)


def test_empty_history() -> None:
    trips = pair_round_trips([], trade_fee_pct=FEE, sell_tax_pct=TAX)
    assert trips.closed == [] and trips.unmatched_sell_qty == 0


def test_ict_day() -> None:
    assert ict_day(datetime(2026, 1, 1, 18, 0, tzinfo=UTC)) == date(2026, 1, 2)
    assert ict_day(datetime(2026, 1, 1, 16, 0)) == date(2026, 1, 1)  # naive = UTC


async def test_service_pairs_real_trades_like_portfolio_service(session) -> None:
    svc = PortfolioService(session, trade_fee_pct=FEE, sell_tax_pct=TAX)
    await svc.buy("u1", "FPT", 1000, 100_000)
    await svc.buy("u1", "FPT", 1000, 110_000)
    await svc.adjust_for_stock_event("u1", "FPT", 0.2, "stock_dividend")
    await svc.sell("u1", "FPT", 1500, 95_000)
    position, _ = await svc.sell("u1", "FPT", 900, 100_000)
    await svc.buy("u2", "FPT", 10, 1_000)  # another user's trade is not read
    await session.commit()
    assert position.closed_at is not None

    trips = await RoundTripService(session, trade_fee_pct=FEE, sell_tax_pct=TAX).closed_trades("u1")
    # Lot 1 → 1200 @ 83,333; lot 2 → 1200 @ 91,667. Sells 1500 then 900 → 3 round trips.
    assert [round(t.qty) for t in trips.closed] == [1200, 300, 900]
    assert trips.closed[0].entry_price == pytest.approx(100_000 / 1.2)
    assert sum(t.pnl for t in trips.closed) == pytest.approx(position.realized_pnl)
    assert trips.unmatched_sell_qty == 0 and trips.open_lots == 0
