"""v2 glossary DTOs (/api/v2/glossary/*, /api/v2/settings/level).

Owner: api segment. Built from ``glossary.terms.Term`` / ``TermMatch`` and the suggestion rows
returned by ``glossary.service.GlossaryService`` (attributes only; no ORM import here).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.ai.agents.glossary_suggest import TERM_MAX
from src.api.dto.v2 import RequestModel
from src.glossary.service import FIND_TEXT_MAX
from src.glossary.terms import Term, TermMatch

LevelValue = Literal["co_ban", "chuyen_sau"]
StatusValue = Literal["pending", "approved", "rejected"]


class TermOut(BaseModel):
    key: str
    term: str
    aliases: list[str]
    definition: str
    example: str
    why: str
    level: LevelValue
    source: Literal["seed", "ai"]
    ai_explained: bool
    label: str | None = None  # "AI giải thích" for approved AI suggestions


class TermListOut(BaseModel):
    items: list[TermOut]
    count: int


class FindIn(RequestModel):
    text: str = Field(max_length=FIND_TEXT_MAX)


class MatchOut(BaseModel):
    key: str
    start: int
    end: int
    text: str


class FindOut(BaseModel):
    matches: list[MatchOut]
    terms: list[TermOut]  # each matched term once, in order of first appearance


class SuggestionOut(BaseModel):
    id: int
    key: str
    term: str
    definition: str
    example: str
    why: str
    level: LevelValue
    status: StatusValue
    source: str
    label: str = "AI giải thích"
    created_at: datetime
    reviewed_at: datetime | None = None


class SuggestionListOut(BaseModel):
    items: list[SuggestionOut]


class SuggestIn(RequestModel):
    term: str = Field(min_length=1, max_length=TERM_MAX)


class LevelIn(RequestModel):
    level: LevelValue


class LevelOut(BaseModel):
    level: LevelValue


def term_out(t: Term) -> TermOut:
    return TermOut(
        key=t.key,
        term=t.term,
        aliases=list(t.aliases),
        definition=t.definition,
        example=t.example,
        why=t.why,
        level=t.level,
        source=t.source,
        ai_explained=t.ai_explained,
        label=t.label,
    )


def match_out(m: TermMatch) -> MatchOut:
    return MatchOut(key=m.key, start=m.start, end=m.end, text=m.text)


def suggestion_out(row: Any) -> SuggestionOut:
    return SuggestionOut(
        id=row.id,
        key=row.key,
        term=row.term,
        definition=row.definition,
        example=row.example,
        why=row.why,
        level=row.level,
        status=row.status,
        source=row.source,
        created_at=row.created_at,
        reviewed_at=row.reviewed_at,
    )
