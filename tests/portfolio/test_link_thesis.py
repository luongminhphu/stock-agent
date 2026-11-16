"""PortfolioService.link_thesis — validation order and typed errors (/link_thesis)."""

from __future__ import annotations

import pytest

from src.platform.db import AsyncSessionLocal
from src.portfolio.service import (
    LinkedThesisNotFoundError,
    PortfolioService,
    PositionNotFoundError,
    ThesisAlreadyLinkedError,
    ThesisNotOwnedError,
    ThesisRef,
    ThesisTickerMismatchError,
)

THESES = {
    7: ThesisRef(id=7, user_id="u1", ticker="fpt", title="FPT tăng trưởng"),
    8: ThesisRef(id=8, user_id="other", ticker="FPT"),
    9: ThesisRef(id=9, user_id="u1", ticker="HPG"),
}


async def _lookup(thesis_id: int) -> ThesisRef | None:
    return THESES.get(thesis_id)


async def _open_fpt() -> None:
    async with AsyncSessionLocal() as s:
        await PortfolioService(s).buy("u1", "FPT", qty=100, price=100_000)
        await s.commit()


async def test_links_thesis_and_persists() -> None:
    await _open_fpt()
    async with AsyncSessionLocal() as s:
        ref = await PortfolioService(s).link_thesis("u1", " fpt ", 7, thesis_lookup=_lookup)
        await s.commit()
    assert ref.title == "FPT tăng trưởng"
    async with AsyncSessionLocal() as s:
        (pos,) = await PortfolioService(s).list_open("u1")
    assert pos.thesis_id == 7

    # Re-linking the same thesis is allowed; a different one is refused.
    async with AsyncSessionLocal() as s:
        await PortfolioService(s).link_thesis("u1", "FPT", 7, thesis_lookup=_lookup)
        with pytest.raises(ThesisAlreadyLinkedError) as exc:
            await PortfolioService(s).link_thesis("u1", "FPT", 9, thesis_lookup=_lookup)
    assert exc.value.current_thesis_id == 7


async def test_no_open_position_is_checked_before_the_thesis() -> None:
    async def must_not_be_called(_: int) -> ThesisRef | None:
        raise AssertionError("thesis looked up before the position check")

    async with AsyncSessionLocal() as s:
        with pytest.raises(PositionNotFoundError):
            await PortfolioService(s).link_thesis("u1", "FPT", 7, thesis_lookup=must_not_be_called)


@pytest.mark.parametrize(
    ("thesis_id", "error"),
    [
        (404, LinkedThesisNotFoundError),
        (8, ThesisNotOwnedError),
        (9, ThesisTickerMismatchError),
    ],
)
async def test_thesis_validation_errors(thesis_id: int, error: type[Exception]) -> None:
    await _open_fpt()
    async with AsyncSessionLocal() as s:
        with pytest.raises(error):
            await PortfolioService(s).link_thesis("u1", "FPT", thesis_id, thesis_lookup=_lookup)
        (pos,) = await PortfolioService(s).list_open("u1")
    assert pos.thesis_id is None
