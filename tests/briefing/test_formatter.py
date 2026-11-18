"""Unit tests for briefing.formatter (PR 2F: title, headline, summary, extremes only).

Pure string tests — no DB, no HTTP.
"""

from __future__ import annotations

from src.ai.schemas import (
    ActionPriority,
    BriefOutput,
    MarketSentiment,
    PrioritizedAction,
    WatchlistTickerSummary,
)
from src.briefing.formatter import (
    EXTREMES_HEADER,
    build_brief_pages,
    format_brief,
    format_eod_brief,
    format_morning_brief,
)

LINE = (
    "VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này "
    "hoặc thấp hơn (≤P5)."
)


def _brief(**kw: object) -> BriefOutput:
    data: dict[str, object] = {
        "headline": "VN-Index ở mức thấp hiếm gặp",
        "summary": "Lợi nhuận 20 phiên của VN-Index thấp hơn gần như mọi giai đoạn trước.",
        "extremes": [LINE],
    }
    data.update(kw)
    return BriefOutput.model_validate(data)


def test_renders_headline_summary_and_extremes_section() -> None:
    text = format_brief(_brief())
    assert "**VN-Index ở mức thấp hiếm gặp**" in text
    assert "thấp hơn gần như mọi giai đoạn" in text
    assert f"**\U0001f4cf {EXTREMES_HEADER}**" in text
    assert f"• {LINE}" in text


def test_legacy_verdict_fields_are_not_rendered() -> None:
    brief = _brief(
        sentiment=MarketSentiment.BULLISH,
        key_movers=["VCB"],
        watchlist_alerts=["HPG vượt MA20"],
        action_items=["Review HPG thesis"],
        portfolio_summary=["VCB nên chốt lời"],
        prioritized_actions=[
            PrioritizedAction(
                ticker="HPG",
                priority=ActionPriority.ACT_TODAY,
                action="Mua thêm HPG",
                rationale="Bullish",
            )
        ],
        ticker_summaries=[WatchlistTickerSummary(ticker="FPT", signal="bearish", one_line="x")],
    )
    text = "\n".join(build_brief_pages(brief, "Morning Brief"))
    for stale in ("Bullish", "VCB", "MA20", "Review HPG", "chốt lời", "Mua thêm", "FPT", "🟢"):
        assert stale not in text


def test_nothing_extreme_renders_one_sentence() -> None:
    brief = BriefOutput(headline="Không có chỉ số nào ở mức cực đoan so với lịch sử.")
    text = format_brief(brief, brief_type="Morning Brief")
    assert text == (
        "**\U0001f4c8 Morning Brief**\n\n**Không có chỉ số nào ở mức cực đoan so với lịch sử.**"
    )


def test_labels_and_title_case() -> None:
    assert "Morning Brief" in format_morning_brief(_brief())
    assert "EOD Brief" in format_eod_brief(_brief())
    assert format_brief(_brief()).startswith("**\U0001f4c8 Brief**")


def test_long_extremes_section_is_paged_without_loss() -> None:
    brief = _brief(extremes=[f"{LINE} #{i}" for i in range(60)])
    pages = build_brief_pages(brief, "EOD Brief", page_limit=1500)
    assert len(pages) > 1 and all(len(p) <= 1500 for p in pages)
    joined = "".join(pages)  # an oversized section is hard-split, never dropped
    assert all(f"#{i}" in joined for i in range(60))
