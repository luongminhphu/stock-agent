"""v2 thesis write routes — quantitative invalidation rules ("khi nào tôi sai?").

Owner: api segment (thin adapter). Rules are validated and stored by
``thesis.ThesisService``; the screens read them back through readmodel.

Endpoints (mounted under /api/v2, owner-only via ``require_api_access``):
    PUT    /theses/{thesis_id}/invalidation-rules  body {"rules": [...]} -> stored rules
           422 INVALID_RULE (Vietnamese message from the domain), 404 THESIS_NOT_FOUND,
           409 THESIS_CLOSED. An empty list clears.
    DELETE /theses/{thesis_id}/invalidation-rules  -> 204; invalidation falls back to the
           belief templates.

``get_db`` commits after the handler; screen caches are evicted after that commit.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_user_id, get_db, get_thesis_service
from src.api.dto.v2 import Envelope, Meta
from src.api.dto.v2.theses import InvalidationRulesIn, InvalidationRulesOut
from src.api.errors import api_error
from src.readmodel.cache_subscriber import invalidate_after_commit
from src.readmodel.ticker_screen import rules_out
from src.thesis.invalidation_rules import InvalidRuleError
from src.thesis.service import ThesisAlreadyClosedError, ThesisNotFoundError

router = APIRouter(prefix="/theses", tags=["v2-theses"])

ThesisId = Annotated[int, Path(ge=1, le=2**31 - 1)]
NOT_FOUND = "Không tìm thấy thesis."
CLOSED = "Thesis đã đóng hoặc tạm dừng: mở lại thesis trước khi sửa điều kiện."


async def _write(
    svc: Any,
    session: AsyncSession,
    user_id: str,
    thesis_id: int,
    rules: list[Any] | None,
) -> Any:
    try:
        if rules is None:
            thesis = await svc.clear_invalidation_rules(thesis_id, user_id)
        else:
            thesis = await svc.set_invalidation_rules(thesis_id, user_id, rules)
    except ThesisNotFoundError as exc:
        raise api_error(404, "THESIS_NOT_FOUND", NOT_FOUND) from exc
    except ThesisAlreadyClosedError as exc:
        raise api_error(409, "THESIS_CLOSED", CLOSED) from exc
    except InvalidRuleError as exc:
        raise api_error(422, "INVALID_RULE", exc.message) from exc
    invalidate_after_commit(session, user_id, thesis_id=thesis_id)
    return thesis


@router.put("/{thesis_id}/invalidation-rules", response_model=Envelope[InvalidationRulesOut])
async def put_invalidation_rules(
    thesis_id: ThesisId,
    body: InvalidationRulesIn,
    user_id: Annotated[str, Depends(get_current_user_id)],
    svc: Annotated[Any, Depends(get_thesis_service)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> Envelope[InvalidationRulesOut]:
    thesis = await _write(svc, session, user_id, thesis_id, list(body.rules))
    out = InvalidationRulesOut.model_validate(
        {"thesis_id": thesis.id, "ticker": str(thesis.ticker).upper(), "rules": rules_out(thesis)}
    )
    return Envelope(data=out, meta=Meta(generated_at=datetime.now(UTC)))


@router.delete("/{thesis_id}/invalidation-rules", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invalidation_rules(
    thesis_id: ThesisId,
    user_id: Annotated[str, Depends(get_current_user_id)],
    svc: Annotated[Any, Depends(get_thesis_service)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    await _write(svc, session, user_id, thesis_id, None)
