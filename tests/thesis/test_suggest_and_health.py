"""A-15 / A-16: SuggestService and ThesisService.get_with_health (thesis segment)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.market.registry import SymbolNotFoundError
from src.thesis.dtos import CreateThesisInput
from src.thesis.scoring_service import ScoringService, score_tier
from src.thesis.service import ThesisNotFoundError, ThesisService
from src.thesis.suggest_service import SuggestService


class _Agent:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    async def suggest(self, **kwargs):  # type: ignore[no-untyped-def]
        self.kwargs = kwargs
        return "draft"


class _Registry:
    def resolve(self, ticker: str):  # type: ignore[no-untyped-def]
        if ticker != "HPG":
            raise SymbolNotFoundError(ticker)
        return SimpleNamespace(
            name="Hòa Phát", sector=SimpleNamespace(value="Thép"), key_metrics="giá HRC"
        )


@pytest.mark.asyncio
async def test_suggest_passes_registry_context_to_agent() -> None:
    agent = _Agent()
    assert await SuggestService(agent, _Registry()).suggest("HPG") == "draft"
    assert agent.kwargs == {
        "ticker": "HPG",
        "company_name": "Hòa Phát",
        "sector": "Thép",
        "extra_context": "Key metrics cần theo dõi: giá HRC",
    }


@pytest.mark.asyncio
async def test_suggest_unknown_ticker_falls_back_to_empty_context() -> None:
    agent = _Agent()
    await SuggestService(agent, _Registry()).suggest("ZZZ")
    assert agent.kwargs["company_name"] == "" and agent.kwargs["extra_context"] == ""


@pytest.mark.asyncio
async def test_get_with_health_matches_scoring_and_precedence(session) -> None:  # type: ignore[no-untyped-def]
    svc = ThesisService(session)
    t = await svc.create(
        CreateThesisInput(
            user_id="u1",
            ticker="HPG",
            title="x",
            entry_price=25_000,
            target_price=30_000,
            stop_loss=22_000,
            assumptions=["a"],
        )
    )
    await session.flush()

    found = await svc.get_with_health(t.id, "u1")
    total, breakdown = ScoringService().compute_with_breakdown(found.thesis)
    assert found.health.total == total and found.health.breakdown == breakdown
    assert (found.health.tier_label, found.health.tier_icon) == score_tier(total)
    assert found.health.score == (t.score if t.score is not None else total)

    t.score = 12.5  # persisted score wins for display; tier still follows computed total
    again = await svc.get_with_health(t.id, "u1")
    assert again.health.score == 12.5 and again.health.total == total

    with pytest.raises(ThesisNotFoundError):
        await svc.get_with_health(t.id, "someone-else")
