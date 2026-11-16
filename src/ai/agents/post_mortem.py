"""PostMortemAgent — rút bài học khi một thesis đóng.

Owner: ai segment. Prompt and model call live here; the thesis segment only
passes the closed-thesis context (A-30: domain segments never call AIClient).
"""

from __future__ import annotations

from src.ai.client import AIClient
from src.ai.prompts._spec import data_block, data_inline
from src.ai.schemas import PostMortemOutput

SYSTEM_PROMPT = """\
Bạn là AI phân tích đầu tư chứng khoán Việt Nam. Nhiệm vụ của bạn là thực hiện post-mortem
một thesis đầu tư vừa đóng, rút ra bài học cụ thể và gắn nhãn pattern hành vi nhà đầu tư.

Yêu cầu đầu ra:
- lesson: 1-2 câu súc tích, rõ nguyên nhân thành công/thất bại
- pattern: 1 nhãn ngắn gọn (snake_case), ví dụ: premature_entry, thesis_drift, catalyst_miss,
  correct_breakout, stop_loss_discipline, overconfidence, position_sizing_error
- verdict: CORRECT | INCORRECT | MIXED | INCONCLUSIVE
- confidence: 0.0-1.0
- memory_tags: 3-5 từ khoá ngắn để index memory (ticker + pattern + market context)
"""


def build_prompt(
    *,
    ticker: str,
    title: str,
    summary: str,
    close_reason: str,
    pnl_str: str,
    lesson_context: str,
) -> str:
    parts = [
        f"Ticker: {ticker}",
        f"Thesis: {data_inline(title)}",
        f"Summary: {data_inline(summary)}",
        f"Close reason: {data_inline(close_reason)}",
        f"P&L: {pnl_str}",
    ]
    if lesson_context:
        parts.append(f"\nBài học lịch sử liên quan:\n{data_block('lessons', lesson_context)}")
    parts.append("\nHãy thực hiện post-mortem và trả về structured output.")
    return "\n".join(parts)


class PostMortemAgent:
    def __init__(self, client: AIClient) -> None:
        self._client = client

    async def analyze(
        self,
        *,
        ticker: str,
        title: str,
        summary: str,
        close_reason: str,
        pnl_str: str,
        lesson_context: str,
    ) -> PostMortemOutput:
        return await self._client.chat(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=build_prompt(
                ticker=ticker,
                title=title,
                summary=summary,
                close_reason=close_reason,
                pnl_str=pnl_str,
                lesson_context=lesson_context,
            ),
            response_schema=PostMortemOutput,
            max_tokens=AIClient.COMPLEX_MAX_TOKENS,
            purpose="post_mortem",
        )
