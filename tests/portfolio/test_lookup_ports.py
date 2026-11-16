"""portfolio services reach thesis/watchlist only through the injected ports (portfolio.ports)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from src.platform import bootstrap
from src.portfolio.pnl_service import PnlService
from src.portfolio.ports import ActiveThesisRef
from src.portfolio.position_sizing_service import PositionSizingService
from src.portfolio.service import PortfolioService
from src.portfolio.trade_usecase import TradeUseCase
from src.thesis.portfolio_lookup import PortfolioThesisLookup

U = "u-thesis-port"


class FakeThesisLookup:
    def __init__(self, active: ActiveThesisRef | None = None, status: str | None = None) -> None:
        self.active = active
        self.status = status
        self.entry_prices: list[tuple[int, str, float]] = []
        self.decisions: list[dict[str, Any]] = []

    async def get_status(self, session: Any, thesis_id: int) -> str | None:
        return self.status

    async def get_active(self, session: Any, user_id: str, ticker: str) -> ActiveThesisRef | None:
        return self.active

    async def record_actual_entry_price(
        self, session: Any, *, thesis_id: int, user_id: str, actual_price: float
    ) -> None:
        self.entry_prices.append((thesis_id, user_id, actual_price))

    async def log_decision(self, session: Any, **kwargs: Any) -> None:
        self.decisions.append(kwargs)


class _Quotes:
    async def get_quote(self, ticker: str) -> Any:
        return SimpleNamespace(price=30_000.0, settled_price=30_000.0)

    def is_market_open(self) -> bool:
        return True


async def test_trade_usecase_auto_wires_and_logs_via_port(session) -> None:
    fake = FakeThesisLookup(active=ActiveThesisRef(id=42, stop_loss=None))
    uc = TradeUseCase(session=session, quote_service=None, thesis_lookup=fake)
    with patch.object(TradeUseCase, "_emit_user_action", return_value=None):
        result = await uc.execute_buy(user_id=U, ticker="HPG", qty=100, price=25_000)

    assert result.thesis_auto_wired is True
    assert fake.entry_prices == [(42, U, 25_000)]
    assert result.decision_logged is True
    assert fake.decisions[0]["thesis_id"] == 42
    assert fake.decisions[0]["decision_type"] == "BUY"


async def test_failing_port_never_blocks_trade(session) -> None:
    class Broken(FakeThesisLookup):
        async def get_active(self, *a: Any, **k: Any) -> ActiveThesisRef | None:
            raise RuntimeError("db down")

    uc = TradeUseCase(session=session, quote_service=None, thesis_lookup=Broken())
    with patch.object(TradeUseCase, "_emit_user_action", return_value=None):
        result = await uc.execute_buy(user_id=U, ticker="FPT", qty=100, price=25_000)
    assert result.thesis_auto_wired is False and result.decision_logged is False


async def test_pnl_reads_thesis_status_via_port(session) -> None:
    fake = FakeThesisLookup(status="active")
    await PortfolioService(session, thesis_lookup=fake).buy(
        user_id=U, ticker="VNM", qty=100, price=25_000, thesis_id=7
    )
    pnl = await PnlService(session, _Quotes(), thesis_lookup=fake).get_position_pnl(U, "VNM")
    assert pnl is not None and pnl.thesis_status == "active"


async def test_sizing_stop_from_port_and_fallback(session) -> None:
    svc = PositionSizingService(
        session, thesis_lookup=FakeThesisLookup(active=ActiveThesisRef(id=1, stop_loss=20_000))
    )
    assert await svc._resolve_stop(U, "HPG", 25_000) == (20_000.0, "thesis")
    no_thesis = PositionSizingService(session, thesis_lookup=FakeThesisLookup())
    _, source = await no_thesis._resolve_stop(U, "HPG", 25_000)
    assert source == "fallback_default"


def test_default_lookup_resolves_without_bootstrap(monkeypatch) -> None:
    monkeypatch.setattr(bootstrap.container, "thesis_lookup", None)
    assert isinstance(bootstrap.get_thesis_lookup(), PortfolioThesisLookup)


class FakeSignalLookup:
    def __init__(self, breakout: bool) -> None:
        self.breakout = breakout
        self.calls: list[tuple[str, int, str]] = []

    async def has_recent_breakout(
        self, session: Any, ticker: str, *, hours: int, user_id: str
    ) -> bool:
        self.calls.append((ticker, hours, user_id))
        return self.breakout


async def test_pyramiding_check_uses_signal_port(session) -> None:
    await PortfolioService(session, thesis_lookup=FakeThesisLookup()).buy(
        user_id=U, ticker="MWG", qty=100, price=20_000
    )
    no_signal = FakeSignalLookup(breakout=False)
    svc = PositionSizingService(session, signal_lookup=no_signal)
    note = await svc._check_pyramiding_discipline(user_id=U, ticker="MWG", entry_price=25_000)
    assert "breakout" in note and no_signal.calls == [("MWG", 48, U)]

    with_signal = PositionSizingService(session, signal_lookup=FakeSignalLookup(breakout=True))
    assert (
        await with_signal._check_pyramiding_discipline(user_id=U, ticker="MWG", entry_price=25_000)
        == ""
    )
