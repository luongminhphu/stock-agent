"""v2 explain route — "Con số này nghĩa là gì?" (glossary step 3, PR 3B).

Owner: api segment (thin adapter). Logic in ``ai.agents.explain_numbers.ExplainNumbersAgent``.

    POST /api/v2/explain  {"kind": "baserate", "numbers": {...}, "level"?: "co_ban"|"chuyen_sau"}
      -> {"data": {"text": str|null, "source": "ai"|"none", "label": "AI diễn giải số liệu"},
          "meta": {...}}

The numbers were computed elsewhere; the client sends them back for a plain-language reading.
``level`` defaults to the owner's saved explain level. AI off, over budget, failing or with a
rejected answer -> ``text: null, source: "none"`` with 200, so the card simply shows nothing.
Body larger than ``EXPLAIN_BODY_MAX`` (by Content-Length) -> 413; ``numbers`` over the JSON
cap -> 422. Answers are cached by the agent (kind + level + numbers), and every AI call
counts against the shared ``AIClient`` daily budget.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.ai.agents.explain_numbers import ExplainLevel, ExplainNumbersAgent
from src.api.deps import get_ai_client_or_none, get_current_user_id, get_db
from src.api.dto.v2 import Envelope, Meta
from src.api.dto.v2.explain import EXPLAIN_BODY_MAX, ExplainIn, ExplainOut
from src.api.errors import api_error
from src.glossary.service import DEFAULT_LEVEL, GlossaryService
from src.platform.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["v2-explain"])


def body_size_cap(request: Request) -> None:
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > EXPLAIN_BODY_MAX:
        raise api_error(413, "PAYLOAD_TOO_LARGE", "Dữ liệu gửi lên quá lớn.")


def get_explain_agent(
    client: Any = Depends(get_ai_client_or_none),
) -> ExplainNumbersAgent | None:
    return None if client is None else ExplainNumbersAgent(client)


async def _level(body: ExplainIn, session: AsyncSession, user_id: str) -> ExplainLevel:
    if body.level is not None:
        return body.level
    try:
        return await GlossaryService(session).get_level(user_id)
    except Exception as exc:  # noqa: BLE001 — the default level is good enough
        logger.warning("api.v2.explain.level_failed", error_type=type(exc).__name__)
        return DEFAULT_LEVEL


@router.post(
    "/explain",
    response_model=Envelope[ExplainOut],
    dependencies=[Depends(body_size_cap)],
)
async def explain(
    body: ExplainIn,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
    agent: ExplainNumbersAgent | None = Depends(get_explain_agent),
) -> Envelope[ExplainOut]:
    text: str | None = None
    if agent is not None:
        level = await _level(body, session, user_id)
        try:
            text = await agent.explain(body.kind, body.numbers, level)
        except Exception as exc:  # noqa: BLE001 — AI is optional here; never leak exc text
            logger.warning(
                "api.v2.explain.ai_failed", kind=body.kind, error_type=type(exc).__name__
            )
    out = ExplainOut(text=text, source="ai" if text else "none")
    return Envelope(data=out, meta=Meta(generated_at=datetime.now(UTC)))
