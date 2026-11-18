"""Prompt pack for BriefingAgent (PR 2F: read the extremes section, never judge the market).

Owner: ai segment.

The model receives the metrics that sit at an extreme of their own history (<= P5 or >= P95,
point in time), already computed and worded by the statistics engine, and writes a short
Vietnamese reading of them. It never forecasts, never recommends buying or selling, never
gives a market lean and never adds a number.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from src.ai.prompts._spec import PromptSpec, data_block, schema_block
from src.ai.schemas import BriefExtremesExplanation

_DOMAIN_RULES = """\
Bạn viết phần mở đầu cho bản tin chứng khoán của một nhà đầu tư cá nhân. Bản tin chỉ nêu các \
chỉ số đang ở mức cực đoan so với lịch sử của chính nó (thấp bằng hoặc dưới P5, cao bằng hoặc \
trên P95). Ứng dụng KHÔNG dự báo, KHÔNG đưa tín hiệu mua/bán và KHÔNG nhận định thị trường \
tốt hay xấu. Việc của bạn chỉ là nói lại các con số đã tính sẵn bằng tiếng Việt đời thường.

Quy tắc bắt buộc:
- Chỉ dùng số liệu có trong khối dữ liệu. Không thêm, không làm tròn khác, không suy ra số mới.
- Nói theo tần suất: "chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 thấp bằng hoặc thấp hơn".
- Khi nhắc tới một chỉ số, nêu số phiên (n) và giai đoạn dữ liệu như trong khối dữ liệu.
- Mức cực đoan chỉ là mô tả vị trí so với quá khứ, không phải tín hiệu và không phải mục tiêu.
- Không dự báo: không viết "sẽ tăng", "sẽ giảm", "dự báo", "chắc chắn", "nhiều khả năng", \
"sắp hồi phục", "đảo chiều".
- Không khuyến nghị: không viết "nên mua", "nên bán", "nên chốt lời", "nên cắt lỗ", \
"khuyến nghị", "cơ hội", "thời điểm tốt".
- Không nhận định xu hướng: không dùng "tích cực", "tiêu cực", "bullish", "bearish", \
"risk-on", "risk-off".
- headline: một câu ngắn, tối đa 15 từ. summary: tối đa 2 câu.
""" + schema_block(BriefExtremesExplanation)

SYSTEM_PROMPT = _DOMAIN_RULES

# Appended to the system prompt on the single retry after a rejected answer.
STRICT_RETRY_RULE = """\
### Lần trả lời trước bị từ chối
Câu trả lời trước có cụm từ dự báo hoặc khuyến nghị ({found}) hoặc dài quá 2 câu. Viết lại: \
chỉ mô tả vị trí của con số so với lịch sử ("chỉ x/n phiên thấp hơn"), dùng thì quá khứ và \
hiện tại, không dùng từ "sẽ", "nên", "dự báo", "khuyến nghị", "chắc chắn"; summary tối đa 2 câu."""

SPEC = PromptSpec(
    agent_name="BriefingAgent",
    system_prompt=SYSTEM_PROMPT,
    output_schema=BriefExtremesExplanation,
    max_tokens=700,
)

_PHASE_LABEL = {"morning": "bản tin sáng (trước phiên)", "eod": "bản tin cuối ngày"}


def build_extremes_prompt(facts: Mapping[str, Any]) -> str:
    """User message: the extremes section as one JSON data block (plain data only).

    ``facts`` keys used: ``phase`` ("morning" | "eod"), ``n_checked`` and ``items`` (a list of
    dicts with str / number values: metric, value, side, frequency, n, period, line).
    """
    phase = str(facts.get("phase") or "morning")
    payload = json.dumps(dict(facts), ensure_ascii=False, indent=2, default=str)
    return f"""Loại bản tin: {_PHASE_LABEL.get(phase, phase)}

Các chỉ số đang ở mức cực đoan so với lịch sử (chỉ được dùng các số này):
{data_block("extremes", payload)}

Trả về BriefExtremesExplanation JSON: headline (một câu ngắn) và summary (tối đa 2 câu), chỉ \
diễn giải các số trên.
"""
