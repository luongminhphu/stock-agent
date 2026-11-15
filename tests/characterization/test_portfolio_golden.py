"""Characterization: portfolio accounting (VWAP có phí, bán, cổ tức, split, sửa giá, edit).

Pins the exact float results that a future Float→Decimal migration (Q4, deferred)
would change. Fee/tax are passed explicitly so a developer's .env cannot leak in.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import async_sessionmaker

from src.portfolio.service import PortfolioService
from tests.characterization.golden import assert_golden

FEE, TAX = 0.0025, 0.001
U = "golden-user"


def _pos(p):
    return {
        "ticker": p.ticker,
        "qty": p.qty,
        "avg_cost": p.avg_cost,
        "realized_pnl": getattr(p, "realized_pnl", None),
        "closed": getattr(p, "closed_at", None) is not None,
    }


def _trade(t):
    return {
        "type": t.trade_type,
        "qty": t.qty,
        "price": t.price,
        "realized_pnl": getattr(t, "realized_pnl", None),
        "fee": getattr(t, "fee", None),
        "tax": getattr(t, "tax", None),
    }


async def test_buy_sell_sequence(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    log = []
    async with factory() as s:
        svc = PortfolioService(s, trade_fee_pct=FEE, sell_tax_pct=TAX)
        for qty, px in ((100, 25_300), (250, 26_150), (400, 24_850.5)):
            p, t = await svc.buy(U, "HPG", qty, px)
            log.append({"op": "buy", "pos": _pos(p), "trade": _trade(t)})
        p, t = await svc.sell(U, "HPG", 300, 27_400)
        log.append({"op": "sell_part", "pos": _pos(p), "trade": _trade(t)})
        p, t = await svc.buy(U, "HPG", 50, 26_000)
        log.append({"op": "buy_again", "pos": _pos(p), "trade": _trade(t)})
        p, t = await svc.sell(U, "HPG", 500, 23_950)
        log.append({"op": "sell_all", "pos": _pos(p), "trade": _trade(t)})
        await s.commit()
    assert_golden("portfolio_buy_sell", log)


async def test_split_dividend_correct_edit(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    log = []
    async with factory() as s:
        svc = PortfolioService(s, trade_fee_pct=FEE, sell_tax_pct=TAX)
        p, t1 = await svc.buy(U, "FPT", 1000, 118_000)
        p, t2 = await svc.buy(U, "FPT", 300, 121_500)
        log.append({"op": "buys", "pos": _pos(p)})
        p, t = await svc.correct_trade(U, t2.id, 120_900)
        log.append({"op": "correct", "pos": _pos(p), "trade": _trade(t)})
        p, t = await svc.apply_stock_split(U, "FPT", 0.15)
        log.append({"op": "split_15pct", "pos": _pos(p), "trade": _trade(t)})
        d = await svc.record_dividend(U, "FPT", p.qty, 2_000)
        log.append(
            {"op": "cash_dividend", "total": d.total_amount, "per_share": d.dividend_per_share}
        )
        p = await svc.edit_position(U, "FPT", avg_cost=100_123.45)
        log.append({"op": "edit_cost", "pos": _pos(p)})
        p, t = await svc.sell(U, "FPT", 495, 131_200)
        log.append({"op": "sell_after_edit", "pos": _pos(p), "trade": _trade(t)})
        await s.commit()
    assert_golden("portfolio_split_dividend", log)
