"""A-06: PortfolioTradesQuery.get assembles the trades view inside readmodel."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.portfolio.service import PortfolioService
from src.readmodel.portfolio_query_service import PortfolioTradesQuery


class _FakeQuotes:
    def __init__(self, prices: dict[str, float], market_open: bool = True) -> None:
        self._prices = prices
        self._open = market_open
        self.bulk_calls: list[list[str]] = []

    async def get_quote(self, ticker: str) -> object:
        return SimpleNamespace(price=self._prices.get(ticker, 0.0))

    def is_market_open(self) -> bool:
        return self._open

    async def get_bulk_quotes(self, tickers: list[str]) -> list[object]:
        self.bulk_calls.append(list(tickers))
        return [
            SimpleNamespace(ticker=t, price=p, settled_price=p)
            for t, p in self._prices.items()
            if t in tickers
        ]


@pytest.mark.asyncio
async def test_no_open_positions_returns_empty_payload_without_quotes(session):
    quotes = _FakeQuotes({})

    out = await PortfolioTradesQuery(session).get("u1", quotes)

    assert out["positions"] == []
    assert quotes.bulk_calls == []


@pytest.mark.asyncio
async def test_live_positions_priced_with_one_bulk_call(session):
    svc = PortfolioService(session)
    await svc.buy("u1", "FPT", qty=1_000.0, price=80_000.0)
    await svc.buy("u1", "HPG", qty=500.0, price=25_000.0)
    quotes = _FakeQuotes({"FPT": 90_000.0}, market_open=True)

    out = await PortfolioTradesQuery(session).get("u1", quotes)

    rows = {r["ticker"]: r for r in out["positions"]}
    assert set(rows) == {"FPT", "HPG"}
    assert rows["FPT"]["current_price"] == 90_000.0
    assert rows["FPT"]["qty"] == 1_000.0
    assert rows["HPG"]["current_price"] is None  # no quote and no snapshot fallback
    assert len(quotes.bulk_calls) == 1
    assert out["source"] == "positions_live+realtime"
