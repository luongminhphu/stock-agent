"""BriefingService — PR 2F: the brief mentions only metrics at an extreme percentile.

Owner direction (18/11/2026): no forecasts, no signals, no market lean. Each listed metric is
<= P5 or >= P95 of its own history (point in time) and carries n and the data period; the AI
only re-reads those numbers and its text must pass ``stats.language``.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import numpy as np
import pandas as pd
import pytest

from src.ai.schemas import BriefExtremesExplanation, BriefOutput, MarketSentiment
from src.briefing.extremes import NO_EXTREMES, UNAVAILABLE, extreme_line
from src.briefing.formatter import build_brief_pages
from src.briefing.models import BriefSnapshot
from src.briefing.service import BriefingService, BriefResult
from src.stats.common import Unavailable
from src.stats.extremes import ExtremesReport, find_extremes
from src.stats.language import find_forbidden

AS_OF = date(2026, 11, 17)
N = 200


def _series(latest: float) -> pd.Series:
    """N sessions: a shuffled 0..N-2 history plus ``latest`` on the last session."""
    rng = np.random.default_rng(7)
    values = np.append(rng.permutation(np.arange(N - 1, dtype=float)), latest)
    index = pd.bdate_range(end=pd.Timestamp(AS_OF), periods=N)
    return pd.Series(values, index=index)


def _report() -> ExtremesReport:
    """VN-Index return at the bottom, HPG volume at the top, FPT return in the middle."""
    return find_extremes(
        {
            "VNINDEX: lợi nhuận 20 phiên": _series(-1.0) / 1000 - 0.05,
            "HPG: khối lượng so với trung bình 20 phiên": _series(500.0) / 100,
            "FPT: lợi nhuận 20 phiên": _series(100.0) / 1000,
        },
        as_of=AS_OF,
        percent=["VNINDEX: lợi nhuận 20 phiên", "FPT: lợi nhuận 20 phiên"],
    )


GOOD = BriefExtremesExplanation(
    headline="VN-Index và HPG ở mức hiếm gặp so với lịch sử",
    summary=(
        "Lợi nhuận 20 phiên của VN-Index thấp nhất trong 200 phiên từ 02/2026 đến 11/2026. "
        "Khối lượng HPG cao hơn mọi phiên trong cùng giai đoạn."
    ),
)
FORECAST = BriefExtremesExplanation(
    headline="VN-Index sẽ hồi phục",
    summary="Thị trường quá bán nên sẽ tăng trở lại, nhà đầu tư nên mua.",
)


def _make_svc(
    session: Any,
    *,
    tickers: list[str],
    report: Any,
    explanation: Any = GOOD,
) -> tuple[BriefingService, AsyncMock, AsyncMock]:
    watchlist = AsyncMock()
    watchlist.get_tickers.return_value = tickers
    stats = AsyncMock()
    if isinstance(report, Exception):
        stats.extremes.side_effect = report
    else:
        stats.extremes.return_value = report
    agent = AsyncMock()
    if isinstance(explanation, Exception):
        agent.explain_extremes.side_effect = explanation
    else:
        agent.explain_extremes.return_value = explanation
    svc = BriefingService(
        session=session,
        briefing_agent=agent,
        watchlist_service=watchlist,
        stats_service=stats,
        # legacy collaborators are accepted and ignored
        pnl_service=object(),
        quote_service=object(),
    )
    return svc, agent, stats


def _rendered(result: BriefResult) -> str:
    return "\n".join(build_brief_pages(result.output, "Morning Brief"))


async def test_extremes_section_lists_only_p5_p95_with_n_and_period(session) -> None:
    report = _report()
    svc, agent, stats = _make_svc(session, tickers=["HPG", "FPT"], report=report)

    result = await svc.generate_morning_brief(user_id="u1")

    stats.extremes.assert_awaited_once_with(["HPG", "FPT"])
    out: BriefOutput = result.output
    assert len(report.items) == 2
    assert len(out.extremes) == 2
    joined = "\n".join(out.extremes)
    assert "FPT" not in joined  # the middle value is not an extreme
    vn, hpg = (next(line for line in out.extremes if key in line) for key in ("VN-Index", "HPG"))
    assert "thấp nhất trong 200 phiên" in vn and "(≤P5)" in vn
    assert "cao nhất trong 200 phiên" in hpg and "(≥P95)" in hpg
    for item in report.items:
        assert item.percentile <= 0.05 or item.percentile >= 0.95
        line = extreme_line(item)
        assert line in out.extremes
        assert f"{item.n} phiên" in line
        assert item.period.text() in line  # "từ MM/YYYY đến MM/YYYY"
    assert out.headline == GOOD.headline and out.summary == GOOD.summary
    assert out.summary_source == "ai"
    facts = agent.explain_extremes.call_args.args[0]
    assert facts["phase"] == "morning" and len(facts["items"]) == 2
    assert {i["n"] for i in facts["items"]} == {N}


async def test_frequency_wording_counts_history() -> None:
    values = list(range(100)) + [3.0]  # 4 earlier values plus today are <= 3
    s = pd.Series(values, index=pd.bdate_range(end=pd.Timestamp(AS_OF), periods=len(values)))
    report = find_extremes({"VCB: khối lượng so với trung bình 20 phiên": s}, as_of=AS_OF)
    (item,) = report.items
    line = extreme_line(item)
    assert line.startswith("VCB khối lượng so với trung bình 20 phiên 3,00 lần: ")
    assert "chỉ 5/101 phiên từ " in line and "ở mức này hoặc thấp hơn (≤P5)." in line


async def test_nothing_extreme_is_one_sentence_without_ai(session) -> None:
    report = find_extremes({"FPT: lợi nhuận 20 phiên": _series(100.0)}, as_of=AS_OF)
    assert report.items == []
    svc, agent, _ = _make_svc(session, tickers=["FPT"], report=report)

    result = await svc.generate_eod_brief(user_id="u1")

    out = result.output
    assert out.headline == NO_EXTREMES == "Không có chỉ số nào ở mức cực đoan so với lịch sử."
    assert out.summary == "" and out.extremes == []
    agent.explain_extremes.assert_not_called()
    body = result.text.split("\n", 1)[1].strip()  # drop the title line
    assert body == f"**{NO_EXTREMES}**"


async def test_forecast_from_ai_falls_back_to_deterministic_lines(session) -> None:
    svc, _, _ = _make_svc(session, tickers=["HPG"], report=_report(), explanation=FORECAST)

    result = await svc.generate_morning_brief(user_id="u1")

    out = result.output
    assert out.summary_source == "rules"
    assert out.summary == ""
    assert out.headline == "2/3 chỉ số đang ở mức cực đoan so với lịch sử của chính nó"
    assert len(out.extremes) == 2
    assert find_forbidden(_rendered(result)) == []


async def test_agent_giving_up_or_failing_keeps_the_numbers(session) -> None:
    for explanation in (None, RuntimeError("AI down")):
        svc, _, _ = _make_svc(session, tickers=[], report=_report(), explanation=explanation)
        result = await svc.generate_morning_brief(user_id="u1")
        assert result.output.summary_source == "rules"
        assert len(result.output.extremes) == 2


@pytest.mark.parametrize(
    "report", [Unavailable(reason="Chưa có dữ liệu giá của các mã này."), RuntimeError("db")]
)
async def test_stats_unavailable_is_said_not_hidden(session, report: Any) -> None:
    svc, agent, _ = _make_svc(session, tickers=["HPG"], report=report)
    result = await svc.generate_morning_brief(user_id="u1")
    assert result.output.headline == UNAVAILABLE
    assert result.output.extremes == []
    agent.explain_extremes.assert_not_called()


async def test_rendered_brief_has_no_verdict_or_forbidden_words(session) -> None:
    svc, _, _ = _make_svc(session, tickers=["HPG", "FPT"], report=_report())
    result = await svc.generate_morning_brief(user_id="u1")
    text = _rendered(result)
    assert find_forbidden(text) == []
    lowered = text.lower()
    for word in ("bullish", "bearish", "risk-on", "risk-off", "hành động hôm nay", "nên mua"):
        assert word not in lowered
    assert result.output.sentiment == MarketSentiment.UNCERTAIN  # legacy field, not rendered
    assert result.output.prioritized_actions == [] and result.output.ticker_summaries == []


async def test_snapshot_persists_the_extremes(session) -> None:
    svc, _, _ = _make_svc(session, tickers=["HPG"], report=_report())
    result = await svc.generate_eod_brief(user_id="u1")
    assert result.snapshot_id is not None
    snap = await session.get(BriefSnapshot, result.snapshot_id)
    assert snap is not None and snap.phase == "eod" and snap.tickers == "HPG"
    stored = BriefOutput.model_validate_json(snap.content)
    assert stored.extremes == result.output.extremes


async def test_stats_service_resolved_from_bootstrap_when_not_injected(
    session, monkeypatch
) -> None:
    import src.platform.bootstrap as boot

    stats = SimpleNamespace(extremes=AsyncMock(return_value=_report()))
    monkeypatch.setattr(boot.container, "stats_service", stats)
    watchlist = AsyncMock()
    watchlist.get_tickers.return_value = ["HPG"]
    agent = AsyncMock()
    agent.explain_extremes.return_value = GOOD
    svc = BriefingService(session=session, briefing_agent=agent, watchlist_service=watchlist)
    result = await svc.generate_morning_brief(user_id="u1")
    stats.extremes.assert_awaited_once_with(["HPG"])
    assert len(result.output.extremes) == 2
