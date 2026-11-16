"""S-21 — QuoteService reuses quotes another process saved to market_quote_cache.

Two QuoteService instances on the same DB stand in for the API and bot processes.
With ``shared_max_age_secs`` > 0, the second one serves fresh rows from the shared
store instead of calling the broker again; stale or missing tickers still go live.
Default (0) keeps the old per-process behaviour.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from src.market.adapters.mock import MockAdapter
from src.market.models import MarketQuoteCache
from src.market.quote_service import Quote, QuoteService, TradingHoursGuard
from src.platform.db import AsyncSessionLocal


class _CountingAdapter(MockAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.bulk_calls: list[list[str]] = []
        self.single_calls: list[str] = []

    async def fetch_bulk_quotes(self, tickers: list[str]) -> list[Quote]:
        self.bulk_calls.append(list(tickers))
        return await super().fetch_bulk_quotes(tickers)

    async def fetch_quote(self, ticker: str) -> Quote:
        self.single_calls.append(ticker)
        return await super().fetch_quote(ticker)


def _svc(adapter: _CountingAdapter, max_age: float) -> QuoteService:
    return QuoteService(
        adapter,
        guard=TradingHoursGuard(always=True),
        session_factory=AsyncSessionLocal,
        shared_max_age_secs=max_age,
    )


async def _drain_persist_tasks() -> None:
    tasks = [t for t in asyncio.all_tasks() if t.get_name().startswith("quote_cache_persist")]
    if tasks:
        await asyncio.gather(*tasks)


async def test_second_process_reads_shared_store() -> None:
    bot_adapter, api_adapter = _CountingAdapter(), _CountingAdapter()
    bot = _svc(bot_adapter, max_age=60)
    api = _svc(api_adapter, max_age=60)

    from_bot = await bot.get_bulk_quotes(["HPG", "FPT"])
    await _drain_persist_tasks()
    from_api = await api.get_bulk_quotes(["HPG", "FPT", "VCB"])
    await _drain_persist_tasks()

    assert bot_adapter.bulk_calls == [["HPG", "FPT"]]
    assert api_adapter.bulk_calls == [["VCB"]]  # only the ticker the store lacked
    by_ticker = {q.ticker: q for q in from_api}
    assert set(by_ticker) == {"HPG", "FPT", "VCB"}
    for q in from_bot:
        assert by_ticker[q.ticker].price == q.price

    # single-quote path uses the store too
    await api.get_quote("FPT")  # in-process cache from the bulk call
    other = _svc(_CountingAdapter(), max_age=60)
    q = await other.get_quote("HPG")
    assert q.price == by_ticker["HPG"].price
    assert other._adapter.single_calls == []  # type: ignore[union-attr]


async def test_stale_rows_are_fetched_live() -> None:
    bot = _svc(_CountingAdapter(), max_age=30)
    await bot.get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()
    old = datetime.now(UTC) - timedelta(minutes=5)
    async with AsyncSessionLocal() as s:
        await s.execute(update(MarketQuoteCache).values(saved_at=old))
        await s.commit()

    api_adapter = _CountingAdapter()
    await _svc(api_adapter, max_age=30).get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()

    assert api_adapter.bulk_calls == [["HPG"]]  # stale → live


async def test_shared_hit_does_not_rewrite_saved_at() -> None:
    bot = _svc(_CountingAdapter(), max_age=60)
    await bot.get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()
    async with AsyncSessionLocal() as s:
        before = (await s.get(MarketQuoteCache, "HPG")).saved_at  # type: ignore[union-attr]

    api_adapter = _CountingAdapter()
    await _svc(api_adapter, max_age=60).get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()

    async with AsyncSessionLocal() as s:
        after = (await s.get(MarketQuoteCache, "HPG")).saved_at  # type: ignore[union-attr]
    assert api_adapter.bulk_calls == []
    assert after == before


async def test_disabled_by_default_keeps_per_process_fetch() -> None:
    bot = QuoteService(
        _CountingAdapter(), guard=TradingHoursGuard(always=True), session_factory=AsyncSessionLocal
    )
    await bot.get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()

    api_adapter = _CountingAdapter()
    api = QuoteService(
        api_adapter, guard=TradingHoursGuard(always=True), session_factory=AsyncSessionLocal
    )
    await api.get_bulk_quotes(["HPG"])
    await _drain_persist_tasks()

    assert api_adapter.bulk_calls == [["HPG"]]
