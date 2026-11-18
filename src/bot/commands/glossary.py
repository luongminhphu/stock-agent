"""Glossary commands cog (step 3, PR 3D): /hoi and /settings level.

Owner: bot segment. Adapter only: lookup, search and the explain level live in
``glossary.service.GlossaryService`` (through ``bot.glossary_ui.GlossaryGateway``; the web
reads and writes the same level through ``/api/v2/settings/level``).

Commands (owner-only through ``OwnerOnlyTree``; every answer is ephemeral):
    /hoi <thuat_ngu>               definition, example, "Vì sao quan trọng", level; autocomplete
                                   over keys, terms and aliases (case/diacritics-insensitive)
    /settings level [cap_do]       set the explain level (Cơ bản / Chuyên sâu); without a value,
                                   show the current one
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from src.bot.commands.base import BaseCog
from src.bot.commands.stats_embeds import FIELD_VALUE_LIMIT, TITLE_LIMIT, clip
from src.bot.discord_helper import COLORS
from src.bot.glossary_ui import (
    LEVEL_LABELS,
    WHY_NAME,
    GlossaryGateway,
    GlossaryPort,
)
from src.glossary.terms import AI_LABEL, LEVELS, Level, Term
from src.platform.logging import get_logger

logger = get_logger(__name__)

QUERY_MAX = 80
AUTOCOMPLETE_LIMIT = 25  # Discord maximum
CHOICE_LIMIT = 100  # Discord: choice name and value <= 100 characters

UNKNOWN_TERM = "Chưa có thuật ngữ này trong từ điển."
UNKNOWN_HINT = "Gõ vài chữ đầu rồi chọn trong danh sách gợi ý, hoặc gửi yêu cầu thêm thuật ngữ trên web (/app)."
LOOKUP_FAILED = "Không tra được thuật ngữ lúc này, thử lại sau."
LEVEL_FAILED = "Không lưu được cấp độ lúc này, thử lại sau."
LEVEL_READ_FAILED = "Không đọc được cấp độ lúc này, thử lại sau."
LEVEL_INFO: dict[Level, str] = {
    "co_ban": "Nút 📖 Giải thích: thuật ngữ Chuyên sâu chỉ hiện định nghĩa, các thuật ngữ khác có thêm ví dụ.",
    "chuyen_sau": "Nút 📖 Giải thích: mọi thuật ngữ đều hiện định nghĩa kèm ví dụ.",
}
LEVEL_FOOTER = "Áp dụng cho cả Discord và web."

_LEVEL_CHOICES = [app_commands.Choice(name=LEVEL_LABELS[lv], value=lv) for lv in LEVELS]


def choice_name(term: Term) -> str:
    """Autocomplete label: the term, then the first alias when it adds something."""
    alias = next((a for a in term.aliases if a.casefold() != term.term.casefold()), None)
    name = f"{term.term} · {alias}" if alias else term.term
    return clip(name, CHOICE_LIMIT)


def build_term_embed(term: Term) -> discord.Embed:
    """Full card for /hoi."""
    embed = discord.Embed(
        title=clip(f"📖 {term.term}", TITLE_LIMIT),
        description=clip(term.definition, 4096),
        color=COLORS.BLUE,
    )
    embed.add_field(name="Ví dụ", value=clip(term.example, FIELD_VALUE_LIMIT), inline=False)
    embed.add_field(name=WHY_NAME, value=clip(term.why, FIELD_VALUE_LIMIT), inline=False)
    embed.add_field(name="Cấp độ", value=LEVEL_LABELS[term.level], inline=True)
    if term.aliases:
        aliases = ", ".join(term.aliases)
        embed.add_field(name="Cách gọi khác", value=clip(aliases, FIELD_VALUE_LIMIT), inline=True)
    footer = "Định nghĩa viết tay"
    if term.ai_explained:
        footer = f"{AI_LABEL} · chủ dự án đã duyệt"
    embed.set_footer(text=footer)
    return embed


def build_unknown_embed(query: str) -> discord.Embed:
    shown = clip(" ".join(query.split()), QUERY_MAX)
    embed = discord.Embed(title=UNKNOWN_TERM, description=UNKNOWN_HINT, color=COLORS.GREY)
    if shown:
        embed.add_field(name="Bạn đã hỏi", value=discord.utils.escape_markdown(shown))
    return embed


class GlossaryCog(BaseCog):
    """``glossary`` is injectable for tests (``GlossaryPort``)."""

    def __init__(self, bot: commands.Bot, glossary: GlossaryPort | None = None) -> None:
        super().__init__(bot)
        self._glossary: GlossaryPort = glossary or GlossaryGateway()

    # ── /hoi ───────────────────────────────────────────────────────────────

    @app_commands.command(name="hoi", description="Hỏi nghĩa một thuật ngữ chứng khoán")
    @app_commands.describe(thuat_ngu="Thuật ngữ, VD: Base rate, Drawdown, cắt lỗ")
    async def hoi(
        self,
        interaction: discord.Interaction,
        thuat_ngu: app_commands.Range[str, 1, QUERY_MAX],
    ) -> None:
        query = str(thuat_ngu)
        try:
            term = (await self._glossary.index()).get(query)
        except Exception as exc:  # noqa: BLE001 — never the exception text
            logger.error("bot.glossary.hoi_failed", error_type=type(exc).__name__)
            await interaction.response.send_message(LOOKUP_FAILED, ephemeral=True)
            return
        embed = build_term_embed(term) if term is not None else build_unknown_embed(query)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @hoi.autocomplete("thuat_ngu")
    async def hoi_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        try:
            index = await self._glossary.index()
        except Exception:  # noqa: BLE001 — no suggestions rather than an error
            return []
        query = current[:QUERY_MAX]
        terms = (
            index.search(query, limit=AUTOCOMPLETE_LIMIT)
            if query.strip()
            else index.by_level()[:AUTOCOMPLETE_LIMIT]
        )
        return [app_commands.Choice(name=choice_name(t), value=t.key[:CHOICE_LIMIT]) for t in terms]

    # ── /settings level ────────────────────────────────────────────────────

    settings_group = app_commands.Group(name="settings", description="Cài đặt cá nhân")

    @settings_group.command(name="level", description="Cấp độ giải thích: Cơ bản hoặc Chuyên sâu")
    @app_commands.describe(cap_do="Cơ bản (mặc định) hoặc Chuyên sâu; bỏ trống để xem cấp hiện tại")
    @app_commands.choices(cap_do=_LEVEL_CHOICES)
    async def settings_level(
        self,
        interaction: discord.Interaction,
        cap_do: app_commands.Choice[str] | None = None,
    ) -> None:
        user_id = self.user_id(interaction)
        if cap_do is None:
            try:
                level = await self._glossary.get_level(user_id)
            except Exception as exc:  # noqa: BLE001
                logger.error("bot.glossary.level_read_failed", error_type=type(exc).__name__)
                await interaction.response.send_message(LEVEL_READ_FAILED, ephemeral=True)
                return
            title = f"Cấp độ hiện tại: {LEVEL_LABELS[level]}"
        else:
            value = cap_do.value
            if value not in LEVELS:
                await interaction.response.send_message(LEVEL_FAILED, ephemeral=True)
                return
            try:
                level = await self._glossary.set_level(user_id, value)
            except Exception as exc:  # noqa: BLE001
                logger.error("bot.glossary.level_failed", error_type=type(exc).__name__)
                await interaction.response.send_message(LEVEL_FAILED, ephemeral=True)
                return
            title = f"Đã chuyển sang cấp {LEVEL_LABELS[level]}"
        embed = discord.Embed(title=title, description=LEVEL_INFO[level], color=COLORS.BLUE)
        embed.set_footer(text=LEVEL_FOOTER)
        await interaction.response.send_message(embed=embed, ephemeral=True)


__all__ = [
    "UNKNOWN_HINT",
    "UNKNOWN_TERM",
    "GlossaryCog",
    "build_term_embed",
    "build_unknown_embed",
    "choice_name",
]
