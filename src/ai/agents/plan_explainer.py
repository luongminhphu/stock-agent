"""PlanExplainer — nút "Giải thích" của Kế hoạch nắm giữ.

Owner: ai segment. Chỉ chạy khi người dùng bấm; không chấm điểm, không đổi trạng thái kế
hoạch, không tạo số liệu mới. Nhiệm vụ duy nhất: diễn giải các con số ĐÃ TÍNH SẴN (đèn,
lý do, điều tôi tin, base rate) bằng lời dễ hiểu cho người không làm tài chính.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from src.ai.client import AIClient
from src.ai.prompts._spec import data_block
from src.platform.logging import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = """Bạn là người giải thích tài chính cho một nhà đầu tư cá nhân KHÔNG có nền tảng tài chính.
Bạn nhận một Plan nắm giữ cổ phiếu đã được hệ thống đánh giá bằng số liệu (Plan status,
lý do, các "điều tôi tin" đúng/sai, khoảng cách tới Stop-loss/Target, và base rate của chính mã —
các lần trước mã ở trạng thái tương tự).

Quy tắc bắt buộc:
- CHỈ dùng số liệu được cung cấp. Không bịa thêm số, tin tức, dự báo giá hay nhận định thị trường.
- Không khuyên mua/bán. Chỉ giải thích tình trạng và các lựa chọn người dùng có thể cân nhắc.
- Viết tiếng Việt đơn giản, câu ngắn. Thuật ngữ tài chính quốc tế GIỮ NGUYÊN tiếng Anh, không dịch:
  Plan, Plan status, Stop-loss, Target, Entry, P&L, Base rate, Win rate, Edge, Median return,
  Max drawdown, Margin, Hedge.
  Lần đầu dùng một thuật ngữ thì giải thích ngắn trong ngoặc, vd "Stop-loss (mức giá bạn chấp nhận là mình sai)".
- Win rate/base rate là thống kê quá khứ, không phải dự báo — nói rõ điều này khi nhắc tới.
- Số viết theo kiểu Việt Nam: 24.350đ, -14,3%.

Trả về JSON:
{"tom_tat": "1-2 câu tình trạng Plan",
 "vi_sao": ["2-4 gạch đầu dòng giải thích vì sao Plan status có màu này"],
 "dieu_can_xem": ["1-3 việc người dùng có thể tự kiểm tra/cân nhắc"],
 "luu_y": "1 câu nhắc giới hạn của số liệu"}"""


class PlanExplanation(BaseModel):
    tom_tat: str = ""
    vi_sao: list[str] = Field(default_factory=list)
    dieu_can_xem: list[str] = Field(default_factory=list)
    luu_y: str = ""


@dataclass(frozen=True)
class HorizonFacts:
    """Base-rate outcome of the ticker for one holding horizon (already computed)."""

    horizon: int
    win_prob: float
    base_win_rate: float
    median_return: float | None
    avg_max_drawdown: float | None
    episodes: int


@dataclass(frozen=True)
class BaseRateFacts:
    """Typed base-rate input of the explainer; the prompt wording is built here, in ai."""

    state_labels: dict[str, str]
    confidence: str
    suggestion: str
    outcomes: tuple[HorizonFacts, ...]

    @classmethod
    def from_report(cls, report: Any) -> BaseRateFacts:
        """Map a ``market.baserate.BaseRateReport`` (labels in Vietnamese, outcome order kept)."""
        from src.market.baserate import FEATURE_LABELS  # noqa: PLC0415

        return cls(
            state_labels={k: FEATURE_LABELS.get(k, {}).get(v, v) for k, v in report.state.items()},
            confidence=report.confidence,
            suggestion=report.suggestion,
            outcomes=tuple(
                HorizonFacts(
                    horizon=h,
                    win_prob=o.win_prob,
                    base_win_rate=o.base_win_rate,
                    median_return=o.median_return,
                    avg_max_drawdown=o.avg_max_drawdown,
                    episodes=o.episodes,
                )
                for h, o in report.outcomes.items()
            ),
        )


def baserate_prompt_payload(facts: BaseRateFacts) -> dict[str, Any]:
    """Prompt-side shape of the base rate (Vietnamese keys the system prompt refers to)."""
    return {
        "trang_thai": facts.state_labels,
        "do_tin_cay": facts.confidence,
        "goi_y_thong_ke": facts.suggestion,
        "ket_qua": {
            f"{o.horizon}_phien": {
                "xac_suat_lai": o.win_prob,
                "muc_nen_cua_ma": o.base_win_rate,
                "trung_vi_loi_nhuan": o.median_return,
                "muc_sut_trung_binh": o.avg_max_drawdown,
                "so_dot": o.episodes,
            }
            for o in facts.outcomes
        },
    }


def build_user_prompt(plan: Mapping[str, Any], baserate: BaseRateFacts | None) -> str:
    payload = {
        "ke_hoach": dict(plan),
        "tien_le": baserate_prompt_payload(baserate) if baserate else "không có",
    }
    return data_block("plan", json.dumps(payload, ensure_ascii=False, default=str))


class PlanExplainer:
    def __init__(self, client: AIClient) -> None:
        self._client = client

    async def explain(
        self, plan: Mapping[str, Any], baserate: BaseRateFacts | None = None
    ) -> PlanExplanation:
        """Explain an evaluated plan (``thesis.plan_service.plan_view`` dict) in plain words."""
        result = await self._client.chat(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=build_user_prompt(plan, baserate),
            response_schema=PlanExplanation,
            temperature=0.1,
            max_tokens=1200,
        )
        logger.info("plan_explainer.done", ticker=plan.get("ticker"))
        return result
