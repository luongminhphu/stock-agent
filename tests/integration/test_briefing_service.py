"""Integration tests for briefing.BriefingService (PR 2F: extremes-only brief).

Uses:
 - in-memory SQLite (from conftest.py)
 - a real market.StatsService over synthetic candles (no network)
 - real BriefingAgent over MockPerplexityClient, real WatchlistService
"""

from __future__ import annotations

from dataclasses import replace

from src.ai.agents.briefing import BriefingAgent
from src.briefing.formatter import build_brief_pages
from src.briefing.service import BriefingService
from src.market.stats_service import MARKET_SYMBOL, StatsService
from src.stats.language import find_forbidden
from src.watchlist.service import AddToWatchlistInput, WatchlistService
from tests.ai.conftest import MockPerplexityClient
from tests.thesis.stats_fakes import TODAY, FakeCandles, _frame

USER = "brief_user"


def _stats() -> StatsService:
    """HPG's last session trades 50x its usual volume: a guaranteed >= P95 metric."""
    candles = FakeCandles(
        {
            "HPG": _frame("HPG", "2018-01-02", 21),
            MARKET_SYMBOL: _frame(MARKET_SYMBOL, "2010-01-04", 22),
        }
    )
    last = candles.bars["HPG"][-1]
    candles.bars["HPG"][-1] = replace(last, volume=last.volume * 50)
    return StatsService(candles, today=lambda: TODAY, session_closed=lambda _t: True)


async def _service(session, payload: dict) -> tuple[BriefingService, MockPerplexityClient]:
    wl_svc = WatchlistService(session)
    await wl_svc.add(AddToWatchlistInput(user_id=USER, ticker="HPG"))
    await session.flush()
    mock = MockPerplexityClient(payload)
    svc = BriefingService(
        session=session,
        watchlist_service=wl_svc,
        briefing_agent=BriefingAgent(mock),  # type: ignore[arg-type]
        stats_service=_stats(),
    )
    return svc, mock


async def test_morning_brief_reads_extremes_of_watchlist_and_vnindex(session):
    payload = {
        "headline": "Khối lượng HPG cao bất thường so với lịch sử",
        "summary": "Khối lượng phiên gần nhất của HPG cao hơn mọi phiên trong dữ liệu.",
    }
    svc, mock = await _service(session, payload)

    result = await svc.generate_morning_brief(user_id=USER)

    out = result.output
    assert result.tickers == ["HPG"]
    assert out.summary_source == "ai" and out.headline == payload["headline"]
    hpg = [line for line in out.extremes if line.startswith("HPG khối lượng")]
    assert len(hpg) == 1 and "(≥P95)" in hpg[0] and "phiên từ " in hpg[0]
    assert all("(≤P5)" in line or "(≥P95)" in line for line in out.extremes)
    user_msg = mock.calls[0]["messages"][1]["content"]
    assert '<data source="extremes">' in user_msg and "HPG" in user_msg
    assert result.snapshot_id is not None


async def test_forecasting_ai_is_retried_once_then_dropped(session):
    payload = {"headline": "HPG sẽ tăng mạnh", "summary": "Nhà đầu tư nên mua HPG."}
    svc, mock = await _service(session, payload)

    result = await svc.generate_eod_brief(user_id=USER)

    assert len(mock.calls) == 2  # first answer + one stricter retry
    assert "Lần trả lời trước bị từ chối" in mock.calls[1]["messages"][0]["content"]
    out = result.output
    assert out.summary_source == "rules" and out.summary == ""
    assert out.extremes  # the deterministic lines remain
    pages = "\n".join(build_brief_pages(out, "EOD Brief"))
    assert find_forbidden(pages) == []
    assert "sẽ tăng" not in pages and "nên mua" not in pages
