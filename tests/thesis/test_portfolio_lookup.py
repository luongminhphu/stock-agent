"""PortfolioThesisLookup — thesis adapter behind portfolio.ports.ThesisLookup."""

from __future__ import annotations

from src.portfolio.ports import ActiveThesisRef, ThesisLookup
from src.thesis.models import Thesis, ThesisStatus
from src.thesis.portfolio_lookup import PortfolioThesisLookup


async def test_get_status_and_active(session) -> None:
    t = Thesis(user_id="u1", ticker="HPG", title="a", status=ThesisStatus.ACTIVE, stop_loss=21.5)
    session.add(t)
    await session.flush()

    lookup: ThesisLookup = PortfolioThesisLookup()
    assert await lookup.get_status(session, t.id) == "active"
    assert await lookup.get_status(session, 999_999) is None
    assert await lookup.get_active(session, "u1", "HPG") == ActiveThesisRef(id=t.id, stop_loss=21.5)
    assert await lookup.get_active(session, "u2", "HPG") is None


async def test_record_actual_entry_price_first_buy_only(session) -> None:
    t = Thesis(user_id="u1", ticker="HPG", title="a", status=ThesisStatus.ACTIVE)
    session.add(t)
    await session.flush()
    lookup = PortfolioThesisLookup()

    # another user's thesis is never touched
    await lookup.record_actual_entry_price(session, thesis_id=t.id, user_id="u2", actual_price=9.0)
    assert t.actual_entry_price is None

    await lookup.record_actual_entry_price(session, thesis_id=t.id, user_id="u1", actual_price=25.0)
    await lookup.record_actual_entry_price(session, thesis_id=t.id, user_id="u1", actual_price=30.0)
    assert t.actual_entry_price == 25.0
