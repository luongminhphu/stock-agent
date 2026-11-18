"""Discord /pretrade embed: Base rate card, summary first, no verdict, within limits."""

from __future__ import annotations

from src.bot.commands.pretrade import (
    BLOCK_TITLE,
    FIELD_VALUE_LIMIT,
    FOOTER,
    MAX_FIELDS,
    TOTAL_LIMIT,
    build_card_embed,
)
from src.thesis.pretrade_card import RiskCheck, StatSection
from tests.api.test_pretrade_routes import make_card

BANNED = ("GO", "NÊN", "BULLISH", "BEARISH", "Confidence", "█")


def _all_text(embed) -> str:  # noqa: ANN001
    parts = [embed.title or "", embed.description or "", embed.footer.text or ""]
    for f in embed.fields:
        parts += [f.name, f.value]
    return "\n".join(parts)


def test_summary_first_then_stats_then_risk_checks():
    card = make_card().model_copy(update={"summary": "Câu một. Câu hai. Câu ba không được hiện."})
    embed = build_card_embed(card)
    assert embed.description == "Câu một. Câu hai."
    names = [f.name for f in embed.fields]
    assert names[:4] == ["📊 Base rate", "📉 Drawdown", "💧 Liquidity", "🌡️ Volatility"]
    assert names[4] == BLOCK_TITLE
    assert "Chưa có Position HPG để bán." in embed.fields[4].value
    assert "20 phiên: 7/11 lần có lãi" in embed.fields[0].value
    assert "Chưa đủ lịch sử giá." in embed.fields[1].value
    assert any(n.startswith("🧠 Diễn giải") for n in names)
    assert any("Mẫu nhỏ (n=11)." in f.value for f in embed.fields)
    assert embed.footer.text == FOOTER


def test_no_verdict_or_advice_wording():
    for action in ("BUY", "SELL", "REDUCE", "HOLD"):
        text = _all_text(build_card_embed(make_card(action=action)))
        for word in BANNED:
            assert word not in text, (action, word)


def test_respects_discord_limits():
    long = "Dòng dữ liệu dài " + "x" * 300
    stats = {
        k: StatSection(
            kind=k,
            available=True,
            summary="Tóm tắt.",
            detail=[long] * 40,
            warnings=[f"{long} {k} {i}" for i in range(10)],
        )
        for k in ("baserate", "drawdown", "liquidity", "vol_regime")
    }
    risks = [RiskCheck(code=f"c{i}", level="warn", message=long) for i in range(40)]
    card = make_card().model_copy(
        update={"stats": stats, "risk_checks": risks, "summary": "Một câu. " * 900}
    )
    embed = build_card_embed(card)
    assert len(embed) <= TOTAL_LIMIT
    assert len(embed.fields) <= MAX_FIELDS
    assert all(len(f.value) <= FIELD_VALUE_LIMIT and f.value for f in embed.fields)
    assert len(embed.title or "") <= 256
    assert embed.footer.text == FOOTER
    assert embed.fields[0].name == "📊 Base rate"
