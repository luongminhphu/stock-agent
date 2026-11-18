"""Glossary use cases: term lookup and detection, AI suggestion review, explain level.

Owner: glossary segment.

* Terms = hand-written seed (``terms_vi.SEED_TERMS``) + suggestions the owner approved. An
  approved suggestion is a ``Term`` with ``source="ai"`` and ``ai_explained=True`` (UI badge
  "AI giải thích"). The seed always wins: a suggestion whose term is (or later becomes) a seed
  key, term or alias is never shown.
* Suggestions are stored ``pending`` and only an explicit ``approve`` call (owner, via the API)
  changes that; nothing here approves automatically. Every text goes through
  ``stats.language.check_plain_language`` and the definition must be exactly one sentence.
* Explain level (``co_ban`` | ``chuyen_sau``) is stored per user; default ``co_ban``.

Write methods commit their own transaction.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from functools import cache
from typing import Literal, cast

from sqlalchemy.ext.asyncio import AsyncSession

from src.glossary.models import KEY_MAX, TERM_MAX, TEXT_MAX, GlossarySuggestion
from src.glossary.repository import LIST_LIMIT_MAX, GlossaryRepository
from src.glossary.terms import LEVELS, GlossaryIndex, Level, Term, TermMatch, build_index, fold
from src.glossary.terms_vi import SEED_TERMS
from src.platform.logging import get_logger
from src.stats.language import count_sentences, find_forbidden

logger = get_logger(__name__)

SuggestionStatus = Literal["pending", "approved", "rejected"]
DEFAULT_LEVEL: Level = "co_ban"
FIND_TEXT_MAX = 20_000


class GlossaryError(Exception):
    """Base class; ``message`` is Vietnamese and safe to show the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidSuggestionError(GlossaryError):
    pass


class DuplicateTermError(GlossaryError):
    pass


class SuggestionNotFoundError(GlossaryError):
    pass


class SuggestionNotPendingError(GlossaryError):
    pass


class InvalidLevelError(GlossaryError):
    pass


@dataclass(frozen=True, slots=True)
class SuggestionInput:
    term: str
    definition: str
    example: str
    why: str
    level: Level = "co_ban"


@cache
def seed_index() -> GlossaryIndex:
    return build_index(SEED_TERMS)


def term_key(term: str) -> str:
    """Stable key for a free-text term: folded, non-alphanumerics collapsed to ``_``."""
    return re.sub(r"[^0-9a-z]+", "_", fold(term)).strip("_")[:KEY_MAX]


def _check_text(field: str, text: str, *, one_sentence: bool = False) -> str:
    value = " ".join(text.split())
    if not value:
        raise InvalidSuggestionError(f"Thiếu nội dung cho mục {field}.")
    if len(value) > TEXT_MAX:
        raise InvalidSuggestionError(f"Mục {field} dài quá {TEXT_MAX} ký tự.")
    if find_forbidden(value):
        raise InvalidSuggestionError(f"Mục {field} có câu chữ dự báo hoặc khuyên mua bán.")
    if one_sentence and count_sentences(value) != 1:
        raise InvalidSuggestionError("Định nghĩa phải đúng một câu.")
    return value


def validate_suggestion(data: SuggestionInput) -> SuggestionInput:
    term = " ".join(data.term.split())
    if not term or len(term) > TERM_MAX:
        raise InvalidSuggestionError(f"Thuật ngữ phải có từ 1 tới {TERM_MAX} ký tự.")
    if not term_key(term):
        raise InvalidSuggestionError("Thuật ngữ cần có ít nhất một chữ hoặc số.")
    if data.level not in LEVELS:
        raise InvalidSuggestionError("Cấp độ phải là co_ban hoặc chuyen_sau.")
    if find_forbidden(term):
        raise InvalidSuggestionError("Thuật ngữ có câu chữ dự báo hoặc khuyên mua bán.")
    return SuggestionInput(
        term=term,
        definition=_check_text("định nghĩa", data.definition, one_sentence=True),
        example=_check_text("ví dụ", data.example),
        why=_check_text("vì sao quan trọng", data.why),
        level=data.level,
    )


def _in_seed(term: str, key: str) -> bool:
    idx = seed_index()
    return idx.owns_form(term) or idx.owns_form(key)


def _as_term(row: GlossarySuggestion) -> Term:
    return Term(
        key=row.key,
        term=row.term,
        definition=row.definition,
        example=row.example,
        why=row.why,
        level=cast(Level, row.level),
        source="ai",
        ai_explained=True,
    )


class GlossaryService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = GlossaryRepository(session)
        self._session = session

    # ── terms ────────────────────────────────────────────────────────────────

    async def index(self) -> GlossaryIndex:
        """Seed terms plus approved suggestions that do not collide with the seed."""
        approved = await self._repo.approved_suggestions()
        if not approved:
            return seed_index()
        extra: dict[str, Term] = {}
        for row in approved:
            if _in_seed(row.term, row.key) or fold(row.term) in extra:
                continue
            extra[fold(row.term)] = _as_term(row)
        return build_index((*SEED_TERMS, *extra.values()))

    async def get(self, key_or_alias: str) -> Term | None:
        return (await self.index()).get(key_or_alias)

    async def list_terms(self, level: Level | None = None, query: str | None = None) -> list[Term]:
        idx = await self.index()
        if query:
            hits = idx.search(query, limit=len(idx.terms))
            return [t for t in hits if level is None or t.level == level]
        return idx.by_level(level)

    async def find_terms(self, text: str) -> list[TermMatch]:
        return (await self.index()).find(text[:FIND_TEXT_MAX])

    # ── AI suggestions ───────────────────────────────────────────────────────

    async def add_pending(self, data: SuggestionInput) -> GlossarySuggestion:
        """Store an AI suggestion as ``pending``. Raises on invalid text or a duplicate term."""
        clean = validate_suggestion(data)
        key = term_key(clean.term)
        if _in_seed(clean.term, key):
            raise DuplicateTermError("Thuật ngữ này đã có trong bảng thuật ngữ.")
        if await self._repo.open_suggestion_with_key(key) is not None:
            raise DuplicateTermError("Thuật ngữ này đã có đề xuất đang chờ duyệt hoặc đã duyệt.")
        row = GlossarySuggestion(
            key=key,
            term=clean.term,
            definition=clean.definition,
            example=clean.example,
            why=clean.why,
            level=clean.level,
            status="pending",
            source="ai",
            created_at=dt.datetime.now(dt.UTC),
        )
        await self._repo.add_suggestion(row)
        await self._session.commit()
        logger.info("glossary.suggestion_added", suggestion_id=row.id, key=key)
        return row

    async def list_suggestions(
        self, status: SuggestionStatus | None = "pending", limit: int = LIST_LIMIT_MAX
    ) -> list[GlossarySuggestion]:
        return await self._repo.list_suggestions(status, limit)

    async def approve(self, suggestion_id: int) -> GlossarySuggestion:
        row = await self._pending(suggestion_id)
        if _in_seed(row.term, row.key):
            raise DuplicateTermError("Thuật ngữ này đã có trong bảng thuật ngữ.")
        other = await self._repo.open_suggestion_with_key(row.key, exclude_id=row.id)
        if other is not None and other.status == "approved":
            raise DuplicateTermError("Thuật ngữ này đã có một đề xuất được duyệt.")
        return await self._review(row, "approved")

    async def reject(self, suggestion_id: int) -> GlossarySuggestion:
        return await self._review(await self._pending(suggestion_id), "rejected")

    async def _pending(self, suggestion_id: int) -> GlossarySuggestion:
        row = await self._repo.get_suggestion(suggestion_id)
        if row is None:
            raise SuggestionNotFoundError("Không tìm thấy đề xuất này.")
        if row.status != "pending":
            raise SuggestionNotPendingError("Đề xuất này đã được xử lý trước đó.")
        return row

    async def _review(
        self, row: GlossarySuggestion, status: SuggestionStatus
    ) -> GlossarySuggestion:
        row.status = status
        row.reviewed_at = dt.datetime.now(dt.UTC)
        await self._session.commit()
        logger.info("glossary.suggestion_reviewed", suggestion_id=row.id, status=status)
        return row

    # ── explain level ────────────────────────────────────────────────────────

    async def get_level(self, user_id: str) -> Level:
        row = await self._repo.get_setting(user_id)
        if row is None or row.explain_level not in LEVELS:
            return DEFAULT_LEVEL
        return row.explain_level

    async def set_level(self, user_id: str, level: Level) -> Level:
        if level not in LEVELS:
            raise InvalidLevelError("Cấp độ phải là co_ban hoặc chuyen_sau.")
        await self._repo.put_explain_level(user_id, level, dt.datetime.now(dt.UTC))
        await self._session.commit()
        return level
