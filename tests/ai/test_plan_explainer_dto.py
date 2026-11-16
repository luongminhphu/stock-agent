"""A-10: PlanExplainer takes a typed BaseRateFacts DTO and builds its prompt payload itself.

The prompt must stay byte-identical to the payload the route used to build by hand.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from src.ai.agents.plan_explainer import (
    BaseRateFacts,
    PlanExplainer,
    PlanExplanation,
    build_user_prompt,
)
from src.ai.prompts._spec import data_block
from src.market.baserate import FEATURE_LABELS, BaseRateReport, Outcome


def _report() -> BaseRateReport:
    o20 = Outcome(20, 12, 0.55, 0.5, 0.5, 0.05, 0.4, 0.7, 0.03, -0.05, 0.1, 0.01, -0.06)
    o120 = Outcome(120, 10, 0.6, 0.6, 0.5, 0.1, 0.5, 0.7, 0.08, -0.1, 0.25, 0.02, -0.10)
    return BaseRateReport(
        ticker="HPG",
        as_of=date(2026, 11, 10),
        state={"valuation": "cheap", "trend": "below_both"},
        matched_on=("valuation",),
        dropped=(),
        matching_days=30,
        outcomes={20: o20, 120: o120},
        analogs=[],
        suggestion="NGHIENG_MUA",
        confidence="trung_binh",
        history_from=None,
    )


def _legacy_payload(rep: BaseRateReport) -> dict:
    # Verbatim copy of the dict the explain route built before this refactor.
    return {
        "trang_thai": {k: FEATURE_LABELS.get(k, {}).get(v, v) for k, v in rep.state.items()},
        "do_tin_cay": rep.confidence,
        "goi_y_thong_ke": rep.suggestion,
        "ket_qua": {
            f"{h}_phien": {
                "xac_suat_lai": o.win_prob,
                "muc_nen_cua_ma": o.base_win_rate,
                "trung_vi_loi_nhuan": o.median_return,
                "muc_sut_trung_binh": o.avg_max_drawdown,
                "so_dot": o.episodes,
            }
            for h, o in rep.outcomes.items()
        },
    }


PLAN = {"id": 1, "ticker": "HPG", "light": "do", "review_by": date(2027, 5, 1)}


def test_prompt_identical_to_legacy_payload() -> None:
    rep = _report()
    legacy = json.dumps(
        {"ke_hoach": PLAN, "tien_le": _legacy_payload(rep)}, ensure_ascii=False, default=str
    )
    # SEC-15: untrusted plan data is wrapped in a <data> block; the JSON inside is unchanged.
    assert build_user_prompt(PLAN, BaseRateFacts.from_report(rep)) == data_block("plan", legacy)


def test_prompt_without_baserate() -> None:
    body = build_user_prompt(PLAN, None).split("\n", 1)[1].rsplit("\n", 1)[0]
    assert json.loads(body)["tien_le"] == "không có"


@pytest.mark.asyncio
async def test_explain_sends_facts_to_client() -> None:
    seen: dict = {}

    class _AI:
        async def chat(self, system_prompt, user_prompt, response_schema, **kw):  # type: ignore[no-untyped-def]
            seen["prompt"] = user_prompt
            return PlanExplanation(tom_tat="ok")

    out = await PlanExplainer(_AI()).explain(PLAN, BaseRateFacts.from_report(_report()))  # type: ignore[arg-type]
    assert out.tom_tat == "ok"
    assert '"120_phien"' in seen["prompt"] and '"so_dot": 10' in seen["prompt"]
