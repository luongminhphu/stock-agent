"""Boundary fix B6: readmodel.universe_query cung cấp known tickers cho market.registry."""

from __future__ import annotations

import pytest

from src.market.registry_loader import RegistryLoader
from src.market.registry_types import Exchange, Sector, SymbolInfo
from src.platform.db import AsyncSessionLocal
from src.readmodel.universe_query import known_tickers, make_known_tickers_provider
from src.watchlist.models import WatchlistItem


@pytest.mark.anyio
async def test_known_tickers_merges_watchlist(monkeypatch) -> None:
    async with AsyncSessionLocal() as s:
        s.add(WatchlistItem(user_id="u1", ticker="hpg"))
        await s.commit()
        assert "HPG" in await known_tickers(s)

    provider = make_known_tickers_provider(AsyncSessionLocal)
    assert "HPG" in await provider()


@pytest.mark.anyio
async def test_registry_loader_adds_db_tickers_via_provider() -> None:
    async def provider() -> set[str]:
        return {"HPG", "ABC"}

    seed = {
        "HPG": SymbolInfo(
            ticker="HPG",
            name="Hoa Phat",
            exchange=Exchange.HOSE,
            sector=Sector.OTHER,
            key_metrics="",
        )
    }
    new = await RegistryLoader(known_tickers_provider=provider)._fetch_db_tickers(seed)
    assert set(new) == {"ABC"} and new["ABC"].sector == Sector.OTHER


async def test_eod_capture_tickers_scopes_positions_and_theses_to_user() -> None:
    from src.portfolio.service import PortfolioService
    from src.readmodel.universe_query import eod_capture_tickers
    from src.thesis.dtos import CreateThesisInput
    from src.thesis.service import ThesisService

    async with AsyncSessionLocal() as s:
        s.add(WatchlistItem(user_id="someone-else", ticker="hpg"))
        await PortfolioService(s).buy("u1", "FPT", qty=100, price=100_000)
        await PortfolioService(s).buy("other", "VNM", qty=100, price=60_000)
        await ThesisService(s).create(CreateThesisInput(ticker="MWG", title="t"), user_id="u1")
        await ThesisService(s).create(CreateThesisInput(ticker="SSI", title="t"), user_id="other")
        await s.commit()

    assert await eod_capture_tickers("u1") == ["FPT", "HPG", "MWG"]
    assert await eod_capture_tickers(None) == ["HPG"]
