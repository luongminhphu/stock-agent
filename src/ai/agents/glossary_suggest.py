"""GlossarySuggestAgent — drafts an entry for a term missing from the glossary.

Owner: ai segment. Callers: api ``POST /api/v2/glossary/suggestions`` (glossary step 3, PR 3B),
which stores the draft through ``glossary.service.GlossaryService.add_pending``: it stays
``pending`` (UI label "AI giải thích") until the owner approves it. This agent never stores,
never approves and imports nothing from the glossary segment.

Output checks (``suggestion_problems``): every field passes ``stats.language``, the definition
is exactly one sentence, no field is empty or longer than ``TEXT_MAX``. A rejected draft gets
one retry with a stricter instruction, then the agent returns ``None`` (log
``ai.glossary_suggest.language_rejected``). No cache: each request is a one-off.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, field_validator

from src.ai.client import AIClient
from src.ai.prompts._spec import data_inline
from src.platform.logging import get_logger
from src.stats.language import count_sentences, find_forbidden

logger = get_logger(__name__)

SuggestLevel = Literal["co_ban", "chuyen_sau"]
TERM_MAX = 80
TEXT_MAX = 600  # same cap as glossary_suggestions text columns
_MAX_ATTEMPTS = 2

SYSTEM_PROMPT = """\
Bạn soạn một mục cho bảng thuật ngữ chứng khoán dành cho người mới bắt đầu ở Việt Nam. Ứng dụng \
KHÔNG dự báo và KHÔNG khuyên mua/bán.

Trả về JSON với 4 trường:
- "definition": ĐÚNG MỘT câu tiếng Việt đời thường nói thuật ngữ là gì, kết thúc bằng dấu chấm.
- "example": một ví dụ đời thường có số cụ thể, tối đa 2 câu.
- "why": vì sao người đầu tư cá nhân cần hiểu thuật ngữ này, tối đa 2 câu.
- "level": "co_ban" nếu người mới cần biết ngay, "chuyen_sau" nếu là khái niệm kỹ thuật.

Quy tắc bắt buộc:
- Thuật ngữ chứng khoán quốc tế giữ nguyên tiếng Anh (Stop-loss, Base rate, P&L, Drawdown...).
- Không dự báo ("sẽ tăng", "sẽ giảm", "dự báo", "chắc chắn"), không khuyến nghị ("nên mua", \
"nên bán", "khuyến nghị", "cơ hội", "thời điểm tốt").
- Không nêu tên mã cổ phiếu cụ thể, không nêu số liệu thị trường hiện tại.
- Nếu không chắc thuật ngữ có nghĩa trong chứng khoán, vẫn viết định nghĩa trung tính, ngắn gọn.

JSON: {"definition": "...", "example": "...", "why": "...", "level": "co_ban"}"""

STRICT_RETRY_RULE = """\
### Lần trả lời trước bị từ chối
Lý do: {found}. Viết lại: definition đúng một câu, không dùng "sẽ", "nên", "dự báo", \
"khuyến nghị", "chắc chắn"."""


class GlossarySuggestion(BaseModel):
    definition: str = ""
    example: str = ""
    why: str = ""
    level: SuggestLevel = "co_ban"

    @field_validator("level", mode="before")
    @classmethod
    def _known_level(cls, v: Any) -> Any:
        return v if v in ("co_ban", "chuyen_sau") else "co_ban"


def _clean(text: str) -> str:
    return " ".join(text.split())


def suggestion_problems(s: GlossarySuggestion) -> list[str]:
    """Why a draft cannot be stored (empty list = acceptable)."""
    problems: list[str] = []
    for name, text in (("definition", s.definition), ("example", s.example), ("why", s.why)):
        if not text:
            problems.append(f"thiếu {name}")
            continue
        if len(text) > TEXT_MAX:
            problems.append(f"{name} dài hơn {TEXT_MAX} ký tự")
        for found in find_forbidden(text):
            if found not in problems:
                problems.append(found)
    if s.definition and count_sentences(s.definition) != 1:
        problems.append("definition không đúng một câu")
    return problems


class GlossarySuggestAgent:
    def __init__(self, client: AIClient) -> None:
        self._client = client

    async def suggest(self, term: str) -> GlossarySuggestion | None:
        """Draft definition / example / why / level for ``term``; ``None`` if rejected twice."""
        term = _clean(term)[:TERM_MAX]
        if not term:
            raise ValueError("term is empty")
        user_prompt = (
            f"Thuật ngữ cần giải thích: {data_inline(term)}\n\n"
            "Trả về JSON với definition, example, why, level."
        )
        system_prompt = SYSTEM_PROMPT
        problems: list[str] = []
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            raw: GlossarySuggestion = await self._client.chat(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema=GlossarySuggestion,
                temperature=0.1,
                max_tokens=700,
                purpose="glossary_suggest",
            )
            draft = GlossarySuggestion(
                definition=_clean(raw.definition),
                example=_clean(raw.example),
                why=_clean(raw.why),
                level=raw.level,
            )
            problems = suggestion_problems(draft)
            if not problems:
                logger.info("ai.glossary_suggest.done", attempt=attempt, level=draft.level)
                return draft
            if attempt < _MAX_ATTEMPTS:
                logger.info("ai.glossary_suggest.language_retry", found=problems)
                system_prompt = (
                    f"{SYSTEM_PROMPT}\n\n{STRICT_RETRY_RULE.format(found=', '.join(problems))}"
                )
        logger.warning("ai.glossary_suggest.language_rejected", found=problems)
        return None
