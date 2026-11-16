"""Q5 / D-19 — every panel values positions with the same price: the official close once
the session is settled, the last match price during the session (Quote.settled_price)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.market.quote_service import Quote


def _quote(price: float, close: float | None) -> Quote:
    return Quote(
        ticker="HPG",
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


@pytest.mark.anyio
@pytest.mark.parametrize(("close", "expected"), [(24_800.0, 24_800.0), (None, 25_000.0)])
async def test_enrichment_price_map_uses_settled_price(close, expected) -> None:
    from src.readmodel import enrichment

    svc = MagicMock()
    svc.get_bulk_quotes = AsyncMock(return_value=[_quote(25_000.0, close)])
    with patch.object(enrichment, "get_quote_service", return_value=svc):
        assert await enrichment.build_price_map(["HPG"]) == {"HPG": expected}


@pytest.mark.anyio
async def test_pnl_service_values_position_at_settled_price() -> None:
    from types import SimpleNamespace

    from src.portfolio.pnl_service import PnlService

    class _QS:
        def is_market_open(self) -> bool:
            return False

        async def get_quote(self, ticker: str) -> Quote:
            return _quote(25_000.0, 24_800.0)

        async def get_bulk_quotes(self, tickers: list[str]) -> list[Quote]:
            return [_quote(25_000.0, 24_800.0)]

    svc = PnlService(MagicMock(), _QS())  # type: ignore[arg-type]
    pos = SimpleNamespace(ticker="HPG", qty=100.0, avg_cost=20_000.0, id=1, thesis_id=None)
    pnl = await svc._calc_position_pnl(pos)  # type: ignore[arg-type]
    assert pnl.current_price == 24_800.0
