"""Prompt pack for PreTradeAgent (PR 2E: explain the Base rate card, never judge the order).

Owner: ai segment.

The model receives deterministic numbers (base rate for the ticker's current state, drawdown,
liquidity, volatility regime, risk checks) as plain data and writes a short Vietnamese reading
of them. It never forecasts, never recommends buying or selling and never adds a number.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from src.ai.prompts._spec import PromptSpec, data_block, schema_block
from src.ai.schemas import PretradeExplanation

_DOMAIN_RULES = """\
Bạn diễn giải số liệu thống kê lịch sử cho một nhà đầu tư cá nhân trước khi họ đặt lệnh. \
Ứng dụng KHÔNG dự báo và KHÔNG đưa tín hiệu mua/bán. Việc của bạn chỉ là nói lại các con số \
đã tính sẵn bằng tiếng Việt đời thường, để người không làm tài chính cũng hiểu.

Quy tắc bắt buộc:
- Chỉ dùng số liệu có trong khối dữ liệu. Không thêm, không làm tròn khác, không suy ra số mới.
- Nói theo tần suất trước tỷ lệ: "29/47 lần giá cao hơn sau 1 tháng", rồi mới tới phần trăm.
- Luôn nêu số lần (n) và giai đoạn dữ liệu (từ tháng/năm đến tháng/năm) khi nhắc tới Base rate.
- Khi có P10/P50/P90: giải thích là khoảng kết quả đã xảy ra (1/10 số lần thấp hơn P10, \
một nửa thấp hơn P50, 1/10 số lần cao hơn P90), không phải mục tiêu giá.
- n dưới 30: nói rõ mẫu nhỏ nên kết quả kém tin cậy.
- Không dự báo: không viết "sẽ tăng", "sẽ giảm", "dự báo", "chắc chắn", "nhiều khả năng tăng".
- Không khuyến nghị: không viết "nên mua", "nên bán", "nên chốt lời", "nên cắt lỗ", \
"khuyến nghị", "thời điểm tốt để vào".
- Kiểm tra rủi ro (risk_checks) là quy tắc cố định của hệ thống: nhắc lại đúng nội dung, \
không thêm ý kiến.
- summary: tối đa 2 câu. points: 0-4 ý, mỗi ý 1 câu ngắn.
- Phần nào báo "chưa có dữ liệu" thì nói chưa có dữ liệu, không đoán.
""" + schema_block(PretradeExplanation)

SYSTEM_PROMPT = _DOMAIN_RULES

# Appended to the system prompt on the single retry after a rejected answer.
STRICT_RETRY_RULE = """\
### Lần trả lời trước bị từ chối
Câu trả lời trước có cụm từ dự báo hoặc khuyến nghị ({found}) hoặc dài quá 2 câu. Viết lại: \
chỉ mô tả điều đã xảy ra trong lịch sử ("x/n lần giá cao hơn"), dùng thì quá khứ, không dùng \
từ "sẽ", "nên", "dự báo", "khuyến nghị", "chắc chắn"; summary tối đa 2 câu."""

SPEC = PromptSpec(
    agent_name="PreTradeAgent",
    system_prompt=SYSTEM_PROMPT,
    output_schema=PretradeExplanation,
    max_tokens=900,
)


_ACTION_LABEL = {
    "BUY": "mua (mở hoặc mua thêm Position)",
    "SELL": "bán toàn bộ Position",
    "REDUCE": "bán một phần Position",
    "HOLD": "tiếp tục giữ, không giao dịch",
}


def build_pretrade_prompt(facts: Mapping[str, Any]) -> str:
    """User message: the card facts as one JSON data block (plain data, no domain objects).

    ``facts`` keys used: ``ticker``, ``intended_action``, ``quantity`` and any number of
    sections (``baserate``, ``drawdown``, ``liquidity``, ``vol_regime``, ``risk_checks``,
    ``invalidation``); every value is a str / number / list / dict.
    """
    action = str(facts.get("intended_action") or "BUY").upper()
    ticker = str(facts.get("ticker") or "").upper()
    payload = json.dumps(dict(facts), ensure_ascii=False, indent=2, default=str)
    return f"""Mã: {ticker}
Lệnh nhà đầu tư đang xem xét: {action} ({_ACTION_LABEL.get(action, action)})

Số liệu đã tính (chỉ được dùng các số này):
{data_block("base_rate_card", payload)}

Trả về PretradeExplanation JSON: summary (tối đa 2 câu) và points (0-4 ý), chỉ diễn giải \
các số trên.
"""
