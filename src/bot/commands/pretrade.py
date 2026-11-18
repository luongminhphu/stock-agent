"""Pretrade command — /pretrade <ticker> [action] [quantity]
Owner: bot segment. Adapter only — no domain logic.

Renders the Base rate card of ``thesis.PreTradeService.check_card``: summary first, then the
statistics, the deterministic risk checks, Thesis invalidation, sizing, the explanation and
data warnings, with the glossary terms footer and the "📖 Giải thích" button
(``bot.glossary_ui``, PR 3D). No verdict, no confidence score and no buy/sell label: the card is historical
statistics, not a forecast or a recommendation.
"""

from __future__ import annotations

import re
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from src.ai.schemas import TradeDecision
from src.bot.commands.base import BaseCog
from src.bot.glossary_ui import GlossaryGateway, GlossaryPort, annotate_embeds, send_with_explain
from src.platform.bootstrap import (
    get_market_regime_service,
    get_pretrade_agent,
    get_quote_service,
    get_ticker_context_service,
)
from src.platform.logging import get_logger

logger = get_logger(__name__)

FOOTER = "Thống kê lịch sử · không phải dự báo hay khuyến nghị"
BLOCK_TITLE = "⛔ Cần xem lại trước khi đặt lệnh"

# Discord embed limits (https://discord.com/developers/docs/resources/message#embed-limits).
TITLE_LIMIT = 256
DESCRIPTION_LIMIT = 4096
FIELD_VALUE_LIMIT = 1024
MAX_FIELDS = 25
TOTAL_LIMIT = 6000
_TOTAL_BUDGET = TOTAL_LIMIT - 100  # headroom for rounding of the clamp marker

_ACTION_LABEL: dict[str, str] = {
    TradeDecision.BUY: "Mua",
    TradeDecision.SELL: "Bán",
    TradeDecision.REDUCE: "Giảm",
    TradeDecision.HOLD: "Giữ",
}

_STAT_TITLE: dict[str, str] = {
    "baserate": "📊 Base rate",
    "drawdown": "📉 Drawdown",
    "liquidity": "💧 Liquidity",
    "vol_regime": "🌡️ Volatility",
}

_ACTION_CHOICES = [
    app_commands.Choice(name="Mua (mở / Mua thêm)", value="BUY"),
    app_commands.Choice(name="Bán toàn bộ", value="SELL"),
    app_commands.Choice(name="Giảm tỷ trọng", value="REDUCE"),
    app_commands.Choice(name="Giữ (xác nhận đang nắm)", value="HOLD"),
]


class PretradeCog(BaseCog):
    def __init__(self, bot: commands.Bot, glossary: GlossaryPort | None = None) -> None:
        super().__init__(bot)
        self._glossary: GlossaryPort = glossary or GlossaryGateway()

    @app_commands.command(
        name="pretrade",
        description="Thẻ Base rate trước khi đặt lệnh (thống kê lịch sử, không khuyến nghị)",
    )
    @app_commands.describe(
        ticker="Ticker, VD: VCB",
        action="Lệnh sắp đặt (mặc định: Mua)",
        quantity="Số lượng dự kiến (cổ phiếu), tuỳ chọn",
    )
    @app_commands.choices(action=_ACTION_CHOICES)
    async def pretrade(
        self,
        interaction: discord.Interaction,
        ticker: str,
        action: app_commands.Choice[str] | None = None,
        quantity: app_commands.Range[int, 1, 10_000_000] | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=False)
        intended_action = action.value if action is not None else "BUY"

        user_id = str(interaction.user.id)
        try:
            from src.platform.db import get_session
            from src.thesis.pretrade_service import PreTradeService

            async with get_session() as session:
                svc = PreTradeService(
                    session=session,
                    quote_service=get_quote_service(),
                    pretrade_agent=get_pretrade_agent(),
                    market_regime_service=get_market_regime_service(),
                    ticker_context_service=get_ticker_context_service(),
                )
                card = await svc.check_card(
                    ticker=ticker,
                    user_id=user_id,
                    intended_action=intended_action,
                    quantity=quantity,
                )
        except Exception as exc:
            logger.error("pretrade.command.error", ticker=ticker, error=type(exc).__name__)
            await self.send_error(
                interaction,
                title="Pre-trade check thất bại",
                description=f"Không lấy được thẻ Base rate cho `{ticker.upper()[:20]}`.",
            )
            return

        embed = build_card_embed(card)
        keys = annotate_embeds([embed], await self._glossary.index())
        await send_with_explain(interaction, embed, keys, self._glossary)


def _clamp(text: str, limit: int = FIELD_VALUE_LIMIT - 24) -> str:
    """Clamp to ``limit`` characters, cutting at the last line break when one is close."""
    if len(text) <= limit:
        return text
    cut = text[: max(limit - 1, 0)]
    last_nl = cut.rfind("\n")
    if last_nl > limit - 200:
        cut = cut[:last_nl]
    return cut.rstrip() + "…"


def _first_sentences(text: str, n: int = 2) -> str:
    """At most ``n`` sentences (decimal commas in numbers, so a period ends a sentence)."""
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p]
    return " ".join(parts[:n])


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"• {line}" for line in lines if line)


def _stat_value(section: Any) -> str:
    if not section.available:
        return f"Chưa có dữ liệu: {section.reason or 'chưa tính được.'}"
    lines = list(section.detail) or [section.summary]
    return _bullets(lines)


def _card_fields(card: Any) -> list[tuple[str, str]]:
    """(name, value) pairs in display order; empty sections are skipped."""
    fields: list[tuple[str, str]] = []

    for kind, title in _STAT_TITLE.items():
        section = card.stats.get(kind)
        if section is not None:
            fields.append((title, _stat_value(section)))

    blocks = [r.message for r in card.risk_checks if r.level == "block"]
    if blocks:
        fields.append((BLOCK_TITLE, _bullets(blocks)))

    notes = [r.message for r in card.risk_checks if r.level != "block"]
    if notes:
        fields.append(("⚠️ Kiểm tra rủi ro", _bullets(notes)))

    if card.invalidation:
        fields.append(
            ("📋 Thesis · điều kiện sai", _bullets([c.summary for c in card.invalidation]))
        )

    if card.sizing_note:
        fields.append(("💰 Position sizing", card.sizing_note))

    expl = card.explanation
    source = "AI diễn giải các con số" if expl.source == "ai" else "Tóm tắt từ số liệu"
    expl_lines = [expl.summary, *(f"• {p}" for p in expl.points if p)]
    fields.append((f"🧠 Diễn giải · {source}", "\n".join(x for x in expl_lines if x)))

    warnings = [w for s in card.stats.values() if s.available for w in s.warnings]
    if warnings:
        fields.append(("❕ Lưu ý về dữ liệu", _bullets(list(dict.fromkeys(warnings)))))
    return [(name, value) for name, value in fields if value.strip()]


def build_card_embed(card: Any) -> discord.Embed:
    """Discord embed of a ``BaseRateCard``; always within Discord's embed limits."""
    action = _ACTION_LABEL.get(card.intended_action, str(card.intended_action))
    qty = f" {card.quantity:,} cp".replace(",", ".") if card.quantity else ""
    title = f"Pre-trade · {action}{qty} {card.ticker}"
    color = discord.Color.gold() if card.blocking else discord.Color.blurple()

    embed = discord.Embed(
        title=_clamp(title, TITLE_LIMIT),
        description=_clamp(_first_sentences(card.summary), DESCRIPTION_LIMIT),
        color=color,
    )
    embed.set_footer(text=FOOTER)

    fields = _card_fields(card)[:MAX_FIELDS]
    # Shrink every value until the whole embed fits, then drop trailing fields if needed.
    for cap in (FIELD_VALUE_LIMIT - 24, 700, 450, 300):
        size = len(embed) + sum(len(n) + len(_clamp(v, cap)) for n, v in fields)
        if size <= _TOTAL_BUDGET:
            break
    while fields and len(embed) + sum(len(n) + len(_clamp(v, cap)) for n, v in fields) > (
        _TOTAL_BUDGET
    ):
        fields.pop()
    for name, value in fields:
        embed.add_field(name=_clamp(name, TITLE_LIMIT), value=_clamp(value, cap), inline=False)
    return embed
