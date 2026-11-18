"""Brief embeds (PR 2F): neutral colour, headline → summary → extremes, no signals, limits."""

from __future__ import annotations

from src.ai.schemas import BriefOutput, MarketSentiment
from src.bot.commands.briefing import (
    BRIEF_COLOUR,
    BRIEF_FOOTER,
    PAGE_LIMIT,
    build_brief_embed,
    build_brief_embeds,
)
from src.briefing.formatter import EXTREMES_HEADER

LINES = [
    "VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên từ 2015 ở mức này hoặc thấp hơn (≤P5).",
    "HPG thanh khoản 5,2 lần: cao nhất trong 1.200 phiên từ 2021 (≥P95).",
]
FORBIDDEN = ("Bullish", "Bearish", "BULLISH", "BEARISH", "\U0001f7e2", "\U0001f534")


def _text(embed) -> str:  # type: ignore[no-untyped-def]
    parts = (embed.title, embed.description, embed.footer.text)
    return " ".join(str(x) for x in parts if x is not None)


def _embed_len(embed) -> int:  # type: ignore[no-untyped-def]
    return len(embed.title or "") + len(embed.description or "") + len(embed.footer.text or "")


def test_neutral_colour_whatever_the_legacy_sentiment() -> None:
    for sentiment in MarketSentiment:
        brief = BriefOutput(headline="h", sentiment=sentiment, extremes=LINES)
        for embed in build_brief_embeds(brief, phase="morning"):
            assert embed.colour is not None and embed.colour.value == BRIEF_COLOUR


def test_headline_then_summary_then_extremes_lines() -> None:
    brief = BriefOutput(
        headline="2/14 chỉ số ở mức cực đoan", summary="Hai chỉ số hiếm gặp.", extremes=LINES
    )

    (embed,) = build_brief_embeds(brief, phase="eod")
    desc = embed.description or ""

    order = [desc.index(s) for s in ("2/14 chỉ số", "Hai chỉ số hiếm", EXTREMES_HEADER, *LINES)]
    assert order == sorted(order)
    assert f"• {LINES[0]}" in desc
    assert embed.footer.text == BRIEF_FOOTER
    assert BRIEF_FOOTER == "Thống kê lịch sử · không phải dự báo hay khuyến nghị"


def test_summary_is_optional() -> None:
    brief = BriefOutput(headline="Không có chỉ số nào.")

    (embed,) = build_brief_embeds(brief, phase="morning")

    assert embed.description == "**Không có chỉ số nào.**"


def test_legacy_verdict_fields_are_never_rendered() -> None:
    brief = BriefOutput.model_validate(
        {
            "headline": "Thị trường",
            "sentiment": "BULLISH",
            "key_movers": ["\U0001f7e2 HPG Bullish"],
            "watchlist_alerts": ["\U0001f534 VNM Bearish"],
            "portfolio_summary": ["Bearish tilt"],
            "action_items": ["Mua HPG"],
            "extremes": LINES,
        }
    )

    text = " ".join(_text(e) for e in build_brief_embeds(brief, phase="morning"))

    assert [w for w in FORBIDDEN if w in text] == []
    assert "Mua HPG" not in text


def test_long_brief_is_split_within_discord_limits() -> None:
    lines = [f"Chỉ số {i}: " + "x" * 180 for i in range(120)] + ["y" * 9000]
    brief = BriefOutput(headline="H" * 900, summary="s" * 3000, extremes=lines)

    embeds = build_brief_embeds(brief, phase="morning")

    assert len(embeds) > 1
    assert embeds[0].title and all(e.title is None for e in embeds[1:])
    for i, embed in enumerate(embeds):
        assert len(embed.description or "") <= PAGE_LIMIT <= 4096
        assert _embed_len(embed) <= 6000
        assert (embed.footer.text or "").endswith(f"({i + 1}/{len(embeds)})")
    joined = "\n".join(e.description or "" for e in embeds)
    for i in range(120):  # every line kept whole
        assert f"• Chỉ số {i}: " + "x" * 180 in joined


def test_empty_brief_still_renders() -> None:
    (embed,) = build_brief_embeds(BriefOutput(headline=""), phase="eod")

    assert embed.description


def test_single_embed_helper_returns_first_page() -> None:
    brief = BriefOutput(headline="h", extremes=LINES)

    first = build_brief_embeds(brief, "eod")[0]
    assert build_brief_embed(brief, "eod").description == first.description
