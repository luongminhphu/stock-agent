"""v2 glossary routes — term explanations, AI suggestion review, explain level.

Owner: api segment (thin adapter). Logic in ``glossary.service.GlossaryService``.

Endpoints (mounted under /api/v2, owner-only via ``require_api_access``):
    GET  /glossary?level=co_ban|chuyen_sau&q=      list (or search) terms
    GET  /glossary/suggestions?status=pending|approved|rejected|all&limit=
    POST /glossary/suggestions {"term": "..."}  AI drafts an entry -> stored ``pending``
         (201, label "AI giải thích"); 409 TERM_DUPLICATE when the term is already in the
         glossary or has an open suggestion; 422 SUGGESTION_INVALID; 503 AI_UNAVAILABLE
         (AI off, failing, over budget or the draft was rejected twice by the validator)
    POST /glossary/suggestions/{id}/approve | /reject
         404 SUGGESTION_NOT_FOUND, 409 SUGGESTION_NOT_PENDING / TERM_DUPLICATE
    POST /glossary/find   {"text": "..."} -> matches with spans (NFC offsets) + matched terms
    GET  /glossary/{key}  key, display term or alias (case/diacritics-insensitive);
                          404 TERM_NOT_FOUND
    GET  /settings/level  -> {"level": "co_ban"} (default)
    PUT  /settings/level  {"level": "co_ban"|"chuyen_sau"}

Suggestions are drafted by ``ai.agents.glossary_suggest.GlossarySuggestAgent`` (PR 3B); clients
never send definition text, and only the owner's approve call publishes one. Unexpected failures -> 500 through ``hide_exc``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.ai.agents.glossary_suggest import GlossarySuggestAgent
from src.api.deps import get_ai_client_or_none, get_current_user_id, get_db
from src.api.dto.v2 import MAX_PAGE_LIMIT, Envelope, Meta
from src.api.dto.v2.glossary import (
    FindIn,
    FindOut,
    LevelIn,
    LevelOut,
    LevelValue,
    SuggestIn,
    SuggestionListOut,
    SuggestionOut,
    TermListOut,
    TermOut,
    match_out,
    suggestion_out,
    term_out,
)
from src.api.errors import api_error, hide_exc
from src.glossary.service import (
    DuplicateTermError,
    GlossaryService,
    InvalidSuggestionError,
    SuggestionInput,
    SuggestionNotFoundError,
    SuggestionNotPendingError,
)

router = APIRouter(tags=["v2-glossary"])

_FAIL = "Không tải được bảng thuật ngữ, thử lại sau."


def _meta() -> Meta:
    return Meta(generated_at=datetime.now(UTC))


def _service(session: AsyncSession = Depends(get_db)) -> GlossaryService:
    return GlossaryService(session)


@router.get("/glossary", response_model=Envelope[TermListOut])
async def list_terms(
    level: LevelValue | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    svc: GlossaryService = Depends(_service),
) -> Envelope[TermListOut]:
    try:
        terms = await svc.list_terms(level=level, query=q)
    except Exception as exc:  # noqa: BLE001 — never leak the exception text
        raise HTTPException(500, detail=hide_exc(exc, _FAIL, event="api.v2.glossary")) from exc
    items = [term_out(t) for t in terms]
    return Envelope(data=TermListOut(items=items, count=len(items)), meta=_meta())


@router.get("/glossary/suggestions", response_model=Envelope[SuggestionListOut])
async def list_suggestions(
    status: Literal["pending", "approved", "rejected", "all"] = "pending",
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = 50,
    svc: GlossaryService = Depends(_service),
) -> Envelope[SuggestionListOut]:
    try:
        rows = await svc.list_suggestions(None if status == "all" else status, limit)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, detail=hide_exc(exc, _FAIL, event="api.v2.glossary")) from exc
    return Envelope(data=SuggestionListOut(items=[suggestion_out(r) for r in rows]), meta=_meta())


def get_suggest_agent(
    client: Any = Depends(get_ai_client_or_none),
) -> GlossarySuggestAgent | None:
    return None if client is None else GlossarySuggestAgent(client)


_AI_DOWN = "AI chưa soạn được định nghĩa cho thuật ngữ này, thử lại sau."


@router.post(
    "/glossary/suggestions",
    response_model=Envelope[SuggestionOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_suggestion(
    body: SuggestIn,
    svc: GlossaryService = Depends(_service),
    agent: GlossarySuggestAgent | None = Depends(get_suggest_agent),
) -> Envelope[SuggestionOut]:
    try:
        existing = await svc.get(body.term)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, detail=hide_exc(exc, _FAIL, event="api.v2.glossary")) from exc
    if existing is not None:  # checked before the paid AI call
        raise api_error(409, "TERM_DUPLICATE", "Thuật ngữ này đã có trong bảng thuật ngữ.")
    if agent is None:
        raise api_error(503, "AI_UNAVAILABLE", _AI_DOWN)
    try:
        draft = await agent.suggest(body.term)
    except Exception as exc:  # noqa: BLE001 — timeout, budget, circuit open, bad JSON
        raise api_error(
            503, "AI_UNAVAILABLE", hide_exc(exc, _AI_DOWN, event="api.v2.glossary.ai")
        ) from exc
    if draft is None:
        raise api_error(503, "AI_UNAVAILABLE", _AI_DOWN)
    try:
        row = await svc.add_pending(
            SuggestionInput(
                term=body.term,
                definition=draft.definition,
                example=draft.example,
                why=draft.why,
                level=draft.level,
            )
        )
    except DuplicateTermError as exc:
        raise api_error(409, "TERM_DUPLICATE", exc.message) from exc
    except InvalidSuggestionError as exc:
        raise api_error(422, "SUGGESTION_INVALID", exc.message) from exc
    except Exception as exc:  # noqa: BLE001
        msg = "Không lưu được đề xuất, thử lại sau."
        raise HTTPException(500, detail=hide_exc(exc, msg, event="api.v2.glossary")) from exc
    return Envelope(data=suggestion_out(row), meta=_meta())


async def _review(svc: GlossaryService, suggestion_id: int, action: str) -> SuggestionOut:
    try:
        row = await (
            svc.approve(suggestion_id) if action == "approve" else svc.reject(suggestion_id)
        )
    except SuggestionNotFoundError as exc:
        raise api_error(404, "SUGGESTION_NOT_FOUND", exc.message) from exc
    except SuggestionNotPendingError as exc:
        raise api_error(409, "SUGGESTION_NOT_PENDING", exc.message) from exc
    except DuplicateTermError as exc:
        raise api_error(409, "TERM_DUPLICATE", exc.message) from exc
    except Exception as exc:  # noqa: BLE001
        msg = "Không lưu được quyết định duyệt, thử lại sau."
        raise HTTPException(500, detail=hide_exc(exc, msg, event="api.v2.glossary")) from exc
    return suggestion_out(row)


@router.post(
    "/glossary/suggestions/{suggestion_id}/approve", response_model=Envelope[SuggestionOut]
)
async def approve_suggestion(
    suggestion_id: Annotated[int, Path(ge=1)],
    svc: GlossaryService = Depends(_service),
) -> Envelope[SuggestionOut]:
    return Envelope(data=await _review(svc, suggestion_id, "approve"), meta=_meta())


@router.post("/glossary/suggestions/{suggestion_id}/reject", response_model=Envelope[SuggestionOut])
async def reject_suggestion(
    suggestion_id: Annotated[int, Path(ge=1)],
    svc: GlossaryService = Depends(_service),
) -> Envelope[SuggestionOut]:
    return Envelope(data=await _review(svc, suggestion_id, "reject"), meta=_meta())


@router.post("/glossary/find", response_model=Envelope[FindOut])
async def find_terms(body: FindIn, svc: GlossaryService = Depends(_service)) -> Envelope[FindOut]:
    try:
        idx = await svc.index()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, detail=hide_exc(exc, _FAIL, event="api.v2.glossary")) from exc
    matches = idx.find(body.text)
    seen: dict[str, TermOut] = {}
    for m in matches:
        t = idx.get(m.key)
        if t is not None and m.key not in seen:
            seen[m.key] = term_out(t)
    return Envelope(
        data=FindOut(matches=[match_out(m) for m in matches], terms=list(seen.values())),
        meta=_meta(),
    )


@router.get("/glossary/{key}", response_model=Envelope[TermOut])
async def get_term(
    key: Annotated[str, Path(min_length=1, max_length=80)],
    svc: GlossaryService = Depends(_service),
) -> Envelope[TermOut]:
    try:
        term = await svc.get(key)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, detail=hide_exc(exc, _FAIL, event="api.v2.glossary")) from exc
    if term is None:
        raise api_error(404, "TERM_NOT_FOUND", "Không tìm thấy thuật ngữ này.")
    return Envelope(data=term_out(term), meta=_meta())


@router.get("/settings/level", response_model=Envelope[LevelOut])
async def get_level(
    user_id: str = Depends(get_current_user_id),
    svc: GlossaryService = Depends(_service),
) -> Envelope[LevelOut]:
    try:
        level = await svc.get_level(user_id)
    except Exception as exc:  # noqa: BLE001
        msg = "Không tải được cài đặt, thử lại sau."
        raise HTTPException(500, detail=hide_exc(exc, msg, event="api.v2.settings")) from exc
    return Envelope(data=LevelOut(level=level), meta=_meta())


@router.put("/settings/level", response_model=Envelope[LevelOut])
async def put_level(
    body: LevelIn,
    user_id: str = Depends(get_current_user_id),
    svc: GlossaryService = Depends(_service),
) -> Envelope[LevelOut]:
    try:
        level = await svc.set_level(user_id, body.level)
    except Exception as exc:  # noqa: BLE001
        msg = "Không lưu được cài đặt, thử lại sau."
        raise HTTPException(500, detail=hide_exc(exc, msg, event="api.v2.settings")) from exc
    return Envelope(data=LevelOut(level=level), meta=_meta())
