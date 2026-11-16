"""D-01 — the schema allows at most one open position per (user, ticker)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from src.platform.db import AsyncSessionLocal
from src.portfolio.models import Position


def _pos(closed: bool = False) -> Position:
    return Position(
        user_id="u-d01",
        ticker="SSI",
        qty=0 if closed else 100,
        avg_cost=30_000,
        opened_at=datetime.now(UTC),
        closed_at=datetime.now(UTC) if closed else None,
    )


@pytest.mark.anyio
async def test_second_open_position_rejected() -> None:
    async with AsyncSessionLocal() as s:
        s.add(_pos())
        await s.flush()
        s.add(_pos())
        with pytest.raises(IntegrityError):
            await s.flush()
        await s.rollback()


@pytest.mark.anyio
async def test_closed_positions_do_not_count() -> None:
    async with AsyncSessionLocal() as s:
        s.add_all([_pos(closed=True), _pos(closed=True), _pos()])
        await s.flush()  # history + one open position is fine
        await s.rollback()
