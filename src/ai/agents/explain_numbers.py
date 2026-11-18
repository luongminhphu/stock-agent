"""ExplainNumbersAgent — "Con số này nghĩa là gì?" under a chart or a card.

Owner: ai segment. Callers: api ``POST /api/v2/explain`` (glossary step 3, PR 3B).

The agent reads numbers that were ALREADY computed elsewhere (base rate, drawdown, liquidity,
volatility regime, valuation, seasonality, decision stats, extremes, price / NAV chart ...) and
returns one or two plain Vietnamese sentences. It never computes, forecasts or advises. Any
``kind`` string is accepted and passed to the model as data.

Output checks (``text_problems``): ``stats.language`` (no forecast / buy-sell wording), at most
two sentences, a length cap, and for ``co_ban`` no percentile notation (P10, P90). A rejected
answer gets one retry with a stricter instruction, then the agent returns ``None`` (log
``ai.explain.language_rejected``) and the caller shows nothing.

Cache: explain agents may cache (CLAUDE.md). ``cache_ttl`` makes ``AIClient`` key the answer on
the full prompt, i.e. on kind + level + the numbers JSON (sorted keys). AI transport errors
(timeout, budget, circuit open, unparsable JSON) propagate to the caller.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel

from src.ai.client import AIClient
from src.ai.prompts._spec import data_block, data_inline
from src.platform.logging import get_logger
from src.stats.language import count_sentences, find_forbidden

logger = get_logger(__name__)

ExplainLevel = Literal["co_ban", "chuyen_sau"]
KIND_MAX = 40
NUMBERS_JSON_MAX = 8192  # bytes of the compact UTF-8 JSON of ``numbers``
TEXT_MAX = 500
MAX_SENTENCES = 2
EXPLAIN_CACHE_TTL = 6 * 3600  # the numbers change at most once per session
_MAX_ATTEMPTS = 2  # first answer + one stricter retry
_PERCENTILE = re.compile(r"\bP\d{1,2}\b")

SYSTEM_PROMPT = """\
Bạn giải thích số liệu thống kê chứng khoán cho một nhà đầu tư cá nhân. Ứng dụng KHÔNG dự báo \
và KHÔNG khuyên mua/bán. Bạn nhận loại số liệu (kind) và các con số đã tính sẵn, rồi trả lời \
câu hỏi "Con số này nghĩa là gì?" bằng 1–2 câu tiếng Việt.

Quy tắc bắt buộc:
- Chỉ dùng các con số có trong khối dữ liệu. Không thêm số, không suy ra số mới, không bịa tin tức.
- Nói theo tần suất trong quá khứ: "7/11 lần trước", "chỉ 12/2.450 phiên".
- Nếu dữ liệu có số mẫu (n, số đợt, số phiên) hoặc giai đoạn dữ liệu thì nhắc tới chúng.
- Mô tả con số, không phải tín hiệu: không dự báo ("sẽ tăng", "sẽ giảm", "dự báo", "chắc chắn", \
"nhiều khả năng", "sắp hồi phục", "đảo chiều"), không khuyến nghị ("nên mua", "nên bán", \
"nên chốt lời", "nên cắt lỗ", "khuyến nghị", "cơ hội", "thời điểm tốt").
- Số viết kiểu Việt Nam: 24.350đ, −14,3%, 0,64 viết thành 64%.
- Tối đa 2 câu, mỗi câu ngắn.

Trả về JSON: {"text": "1-2 câu"}"""

LEVEL_RULES: dict[ExplainLevel, str] = {
    "co_ban": (
        "Cấp độ: Cơ bản. Người đọc mới bắt đầu. Dùng từ đời thường, không dùng ký hiệu "
        'phân vị như P10, P90, P5, P95 (nói "trong 10% lần tệ nhất" thay vào đó), không dùng '
        "thuật ngữ kỹ thuật nếu không cần; nếu phải dùng một thuật ngữ thì giải thích ngắn "
        "trong ngoặc."
    ),
    "chuyen_sau": (
        "Cấp độ: Chuyên sâu. Người đọc đã quen số liệu. Có thể dùng P10/P90, median, "
        "drawdown, độ biến động và các thuật ngữ thống kê, vẫn giữ 1–2 câu."
    ),
}

STRICT_RETRY_RULE = """\
### Lần trả lời trước bị từ chối
Câu trả lời trước bị từ chối vì: {found}. Viết lại: chỉ mô tả con số so với quá khứ \
("x/n lần trước"), dùng thì quá khứ và hiện tại, không dùng "sẽ", "nên", "dự báo", \
"khuyến nghị", "chắc chắn"; tối đa 2 câu."""


class NumbersExplanation(BaseModel):
    text: str = ""


def numbers_json(numbers: Mapping[str, Any]) -> str:
    """Canonical compact JSON (sorted keys): the same numbers always give the same prompt."""
    return json.dumps(
        dict(numbers), ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )


def text_problems(text: str, level: ExplainLevel) -> list[str]:
    """Why an explanation cannot be shown (empty list = acceptable)."""
    if not text.strip():
        return ["câu trả lời rỗng"]
    problems = list(find_forbidden(text))
    if count_sentences(text) > MAX_SENTENCES:
        problems.append(f"dài hơn {MAX_SENTENCES} câu")
    if len(text) > TEXT_MAX:
        problems.append(f"dài hơn {TEXT_MAX} ký tự")
    if level == "co_ban" and _PERCENTILE.search(text):
        problems.append("dùng ký hiệu phân vị (P10/P90) ở cấp độ Cơ bản")
    return problems


def build_user_prompt(kind: str, numbers_text: str) -> str:
    return (
        f"Loại số liệu (kind): {data_inline(kind)}\n\n"
        "Các con số đã tính sẵn (chỉ được dùng các số này):\n"
        f"{data_block('numbers', numbers_text)}\n\n"
        'Trả về JSON {"text": ...}: 1–2 câu trả lời "Con số này nghĩa là gì?".'
    )


class ExplainNumbersAgent:
    def __init__(self, client: AIClient, *, cache_ttl: int = EXPLAIN_CACHE_TTL) -> None:
        self._client = client
        self._cache_ttl = cache_ttl

    async def explain(
        self, kind: str, numbers: Mapping[str, Any], level: ExplainLevel = "co_ban"
    ) -> str | None:
        """1–2 plain sentences about ``numbers``; ``None`` when both attempts were rejected."""
        kind = " ".join(kind.split())[:KIND_MAX]
        if level not in LEVEL_RULES:
            level = "co_ban"
        payload = numbers_json(numbers)
        if len(payload.encode()) > NUMBERS_JSON_MAX:
            raise ValueError(f"numbers JSON larger than {NUMBERS_JSON_MAX} bytes")
        base_system = f"{SYSTEM_PROMPT}\n\n{LEVEL_RULES[level]}"
        system_prompt = base_system
        user_prompt = build_user_prompt(kind, payload)
        problems: list[str] = []
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            result: NumbersExplanation = await self._client.chat(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema=NumbersExplanation,
                temperature=0.1,
                max_tokens=400,
                purpose="explain_numbers",
                cache_ttl=self._cache_ttl,
            )
            text = " ".join(result.text.split())
            problems = text_problems(text, level)
            if not problems:
                logger.info("ai.explain.done", kind=kind, level=level, attempt=attempt)
                return text
            if attempt < _MAX_ATTEMPTS:
                logger.info("ai.explain.language_retry", kind=kind, found=problems)
                system_prompt = (
                    f"{base_system}\n\n{STRICT_RETRY_RULE.format(found=', '.join(problems))}"
                )
        logger.warning("ai.explain.language_rejected", kind=kind, level=level, found=problems)
        return None
