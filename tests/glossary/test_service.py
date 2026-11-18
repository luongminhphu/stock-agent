"""AI suggestion lifecycle and the explain-level setting."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.glossary.service import (
    DuplicateTermError,
    GlossaryService,
    InvalidLevelError,
    InvalidSuggestionError,
    SuggestionInput,
    SuggestionNotFoundError,
    SuggestionNotPendingError,
    term_key,
)
from src.glossary.terms import AI_LABEL

GOOD = SuggestionInput(
    term="Free float",
    definition="Free float là số cổ phiếu được tự do mua bán trên sàn, không bị cổ đông lớn nắm giữ lâu dài.",
    example="Công ty có 100 triệu cổ, cổ đông lớn giữ 70 triệu thì Free float là 30 triệu cổ.",
    why="Free float nhỏ khiến giá dễ biến động mạnh vì ít cổ phiếu được giao dịch.",
    level="chuyen_sau",
)


async def test_add_pending_is_never_auto_approved(session: AsyncSession) -> None:
    svc = GlossaryService(session)
    row = await svc.add_pending(GOOD)
    assert row.status == "pending" and row.source == "ai" and row.reviewed_at is None
    assert row.key == "free_float" == term_key("Free float")
    # Not visible as a term until the owner approves it.
    assert await svc.get("free float") is None
    assert not await svc.find_terms("Free float của mã này nhỏ")
    assert [r.id for r in await svc.list_suggestions("pending")] == [row.id]
    assert await svc.list_suggestions("approved") == []


async def test_approve_makes_it_a_term_labelled_ai(session: AsyncSession) -> None:
    svc = GlossaryService(session)
    row = await svc.add_pending(GOOD)
    approved = await svc.approve(row.id)
    assert approved.status == "approved" and approved.reviewed_at is not None
    term = await svc.get("FREE-FLOAT")
    assert term is not None and term.ai_explained and term.source == "ai"
    assert term.label == AI_LABEL == "AI giải thích"
    assert [m.key for m in await svc.find_terms("Free float nhỏ, Stop-loss gần")] == [
        "free_float",
        "stop_loss",
    ]
    assert "free_float" in [t.key for t in await svc.list_terms(level="chuyen_sau")]
    with pytest.raises(SuggestionNotPendingError):
        await svc.approve(row.id)
    with pytest.raises(SuggestionNotPendingError):
        await svc.reject(row.id)


async def test_reject_keeps_it_hidden_and_allows_a_new_proposal(session: AsyncSession) -> None:
    svc = GlossaryService(session)
    row = await svc.add_pending(GOOD)
    rejected = await svc.reject(row.id)
    assert rejected.status == "rejected" and rejected.reviewed_at is not None
    assert await svc.get("free float") is None
    again = await svc.add_pending(GOOD)
    assert again.id != row.id and again.status == "pending"


async def test_duplicates_are_rejected(session: AsyncSession) -> None:
    svc = GlossaryService(session)
    for seed_form in ("Stop-loss", "cắt lỗ", "CAT LO", "stop_loss", "P&L"):
        with pytest.raises(DuplicateTermError):
            await svc.add_pending(replace(GOOD, term=seed_form))
    await svc.add_pending(GOOD)
    with pytest.raises(DuplicateTermError):
        await svc.add_pending(replace(GOOD, term="free-float"))


@pytest.mark.parametrize(
    "bad",
    [
        replace(GOOD, definition="Free float là phần cổ phiếu tự do. Nó quan trọng."),
        replace(GOOD, definition="Free float nhỏ thì giá sẽ tăng mạnh."),
        replace(GOOD, why="Bạn nên mua mã có Free float lớn."),
        replace(GOOD, example="   "),
        replace(GOOD, term=""),
        replace(GOOD, term="x" * 81),
        replace(GOOD, term="!!!"),
        replace(GOOD, level="expert"),  # type: ignore[arg-type]
    ],
)
async def test_invalid_suggestions_are_refused(session: AsyncSession, bad: SuggestionInput) -> None:
    with pytest.raises(InvalidSuggestionError):
        await GlossaryService(session).add_pending(bad)
    assert await GlossaryService(session).list_suggestions(None) == []


async def test_unknown_suggestion(session: AsyncSession) -> None:
    with pytest.raises(SuggestionNotFoundError):
        await GlossaryService(session).approve(999)


async def test_level_defaults_to_co_ban_and_persists(session: AsyncSession) -> None:
    svc = GlossaryService(session)
    assert await svc.get_level("owner") == "co_ban"
    assert await svc.set_level("owner", "chuyen_sau") == "chuyen_sau"
    assert await svc.get_level("owner") == "chuyen_sau"
    assert await svc.get_level("someone-else") == "co_ban"
    await svc.set_level("owner", "co_ban")
    assert await svc.get_level("owner") == "co_ban"
    with pytest.raises(InvalidLevelError):
        await svc.set_level("owner", "expert")  # type: ignore[arg-type]
