"""Briefing commands cog.

Owner: bot segment.
Adapter only: parse Discord interaction → call BriefingService (built by
``platform.bootstrap.build_briefing_service``) → render the embeds, each with the glossary terms footer; the last message carries the
"📖 Giải thích" button (``bot.glossary_ui``, PR 3D).

NO business logic here. BriefingService owns the flow. The embed shows the headline, the
optional AI summary and the extremes lines (PR 2F); it has a neutral colour and never
renders the legacy verdict fields (sentiment, signals, prioritized actions).
"""

from __future__ import annotations

from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from src.ai.schemas import BriefOutput
from src.bot.access import OwnerOnlyView
from src.bot.commands.base import BaseCog
from src.bot.commands.stats_embeds import FOOTER, TITLE_LIMIT, clip
from src.bot.discord_helper import COLORS
from src.bot.glossary_ui import (
    ExplainButton,
    ExplainView,
    GlossaryGateway,
    GlossaryPort,
    annotate_embeds,
)
from src.briefing.formatter import EXTREMES_HEADER
from src.platform.bootstrap import build_briefing_service
from src.platform.db import get_session
from src.platform.logging import get_logger

logger = get_logger(__name__)

# PR 2F: a brief carries no market lean, so its colour never follows ``sentiment``.
BRIEF_COLOUR = COLORS.NEUTRAL
BRIEF_FOOTER = FOOTER
EMPTY_BRIEF = "Không có nội dung brief."

# Discord: description <= 4096 and the whole embed <= 6000 characters. Pages stay well
# under both, leaving room for the title and the footer.
PAGE_LIMIT = 4000
_HEADLINE_LIMIT = 500
_SUMMARY_LIMIT = 1500

_OUTCOME_LABEL = {
    "acted": "\u2705 \u0110\u00e3 th\u1ef1c hi\u1ec7n",
    "watching": "\U0001f440 \u0110ang theo d\u00f5i",
    "skipped": "\u23ed Skip h\u00f4m nay",
}


class BriefFeedbackView(OwnerOnlyView):
    """Discord View attached to a brief embed for capturing user outcome.

    Three buttons: acted / watching / skipped.
    On click: persist BriefFeedback via BriefingService, send ephemeral confirm.
    Timeout: 4 hours — covers a full trading session.
    With ``explain`` (glossary keys) a "📖 Giải thích" button is added; it stays usable
    after the feedback buttons are disabled.
    """

    def __init__(
        self,
        snapshot_id: int,
        user_id: str,
        *,
        explain: tuple[str, ...] = (),
        glossary: GlossaryPort | None = None,
    ) -> None:
        super().__init__(timeout=14400)  # 4h
        self._snapshot_id = snapshot_id
        self._user_id = user_id
        if explain:
            self.add_item(ExplainButton(explain, glossary or GlossaryGateway()))

    @discord.ui.button(
        label="\u2705 \u0110\u00e3 th\u1ef1c hi\u1ec7n", style=discord.ButtonStyle.success
    )
    async def btn_acted(
        self, interaction: discord.Interaction, button: discord.ui.Button[Any]
    ) -> None:
        await self._record(interaction, outcome="acted")

    @discord.ui.button(
        label="\U0001f440 \u0110ang theo d\u00f5i", style=discord.ButtonStyle.secondary
    )
    async def btn_watching(
        self, interaction: discord.Interaction, button: discord.ui.Button[Any]
    ) -> None:
        await self._record(interaction, outcome="watching")

    @discord.ui.button(label="\u23ed Skip h\u00f4m nay", style=discord.ButtonStyle.danger)
    async def btn_skipped(
        self, interaction: discord.Interaction, button: discord.ui.Button[Any]
    ) -> None:
        await self._record(interaction, outcome="skipped")

    async def _record(self, interaction: discord.Interaction, outcome: str) -> None:
        """Persist feedback and send ephemeral confirmation."""
        try:
            async with get_session() as session:
                svc = build_briefing_service(session)
                await svc.record_feedback(
                    brief_snapshot_id=self._snapshot_id,
                    user_id=self._user_id,
                    outcome=outcome,
                )
        except Exception as exc:
            logger.error(
                "briefing.feedback_view.error",
                snapshot_id=self._snapshot_id,
                outcome=outcome,
                error=str(exc),
            )

        label = _OUTCOME_LABEL.get(outcome, outcome)
        await interaction.response.send_message(f"Ghi nh\u1eadn: **{label}**", ephemeral=True)
        has_explain = False
        for child in self.children:
            if isinstance(child, ExplainButton):
                has_explain = True
            elif isinstance(child, discord.ui.Button):
                child.disabled = True
        await interaction.message.edit(view=self)  # type: ignore[union-attr]
        if not has_explain:
            self.stop()


class BriefingCog(BaseCog):
    """Slash commands for market briefs; ``glossary`` is injectable for tests."""

    def __init__(self, bot: commands.Bot, glossary: GlossaryPort | None = None) -> None:
        super().__init__(bot)
        self._glossary: GlossaryPort = glossary or GlossaryGateway()

    @app_commands.command(name="morning_brief", description="Generate your morning market brief")
    async def morning_brief(self, interaction: discord.Interaction) -> None:
        await self._run_brief(interaction, phase="morning")

    @app_commands.command(name="eod_brief", description="Generate your end-of-day market brief")
    async def eod_brief(self, interaction: discord.Interaction) -> None:
        await self._run_brief(interaction, phase="eod")

    async def _run_brief(self, interaction: discord.Interaction, phase: str) -> None:
        await interaction.response.defer(ephemeral=False)
        user_id = self.user_id(interaction)

        try:
            async with self.db_session() as session:
                svc = build_briefing_service(session)
                if phase == "morning":
                    brief_result = await svc.generate_morning_brief(user_id=user_id)
                else:
                    brief_result = await svc.generate_eod_brief(user_id=user_id)
                await session.commit()
        except Exception as exc:
            logger.error("briefing.command.error", phase=phase, error=str(exc))
            await self.send_error(
                interaction,
                title="Brief generation failed",
                description="Không tạo được brief, thử lại sau.",
            )
            return

        if brief_result.output is None:
            # BriefResult.output = None khi agent fallback về text thuần → gửi text,
            # không đưa None vào build_brief_embeds (mypy M2).
            await interaction.followup.send(brief_result.text[:1900] or "Không có nội dung brief.")
            return

        embeds = build_brief_embeds(brief_result.output, phase=phase)
        keys = annotate_embeds(embeds, await self._glossary.index())

        # Discord enforces a 6000-char *total* limit per message across all embeds.
        # Send each embed as its own message to avoid the limit entirely.
        # BriefFeedbackView (or, without a snapshot, the explain view) only on the last message.
        for i, embed in enumerate(embeds):
            is_last = i == len(embeds) - 1
            if is_last and brief_result.snapshot_id is not None:
                view = BriefFeedbackView(
                    snapshot_id=brief_result.snapshot_id,
                    user_id=user_id,
                    explain=keys,
                    glossary=self._glossary,
                )
                await interaction.followup.send(embed=embed, view=view, ephemeral=False)
            elif is_last and keys:
                explain = ExplainView(keys, self._glossary)
                explain.message = await interaction.followup.send(
                    embed=embed, view=explain, ephemeral=False, wait=True
                )
            else:
                await interaction.followup.send(embed=embed, ephemeral=False)


def _inline(text: str) -> str:
    return " ".join(text.split())


def _pieces(brief: BriefOutput) -> list[str]:
    """Headline, optional summary, then the extremes lines; "" marks a blank line."""
    headline = _inline(brief.headline or "")
    pieces = [f"**{clip(headline, _HEADLINE_LIMIT)}**" if headline else EMPTY_BRIEF]
    summary = _inline(brief.summary or "")
    if summary:
        pieces += ["", clip(summary, _SUMMARY_LIMIT)]
    lines = [_inline(line) for line in brief.extremes if line and line.strip()]
    if lines:
        pieces += ["", f"**{EXTREMES_HEADER}**"]
        pieces += [clip(f"\u2022 {line}", PAGE_LIMIT) for line in lines]
    return pieces


def brief_pages(brief: BriefOutput, limit: int = PAGE_LIMIT) -> list[str]:
    """Pack the brief into descriptions of at most ``limit`` characters.

    A line is never split across pages; an over-long line is clipped. Only the
    PR 2F fields are read: the legacy verdict fields (sentiment, signals, actions)
    of old snapshots are never shown.
    """
    pages: list[str] = []
    current: list[str] = []
    for piece in _pieces(brief):
        if not current and not piece:
            continue  # no blank line at the top of a page
        candidate = "\n".join([*current, piece])
        if current and len(candidate) > limit:
            pages.append("\n".join(current).rstrip())
            current = [piece] if piece else []
        else:
            current.append(piece)
    if current:
        pages.append("\n".join(current).rstrip())
    return pages or [EMPTY_BRIEF]


def build_brief_embeds(brief: BriefOutput, phase: str) -> list[discord.Embed]:
    """Convert BriefOutput → list[discord.Embed], one embed per page.

    Page 1 gets the title; continuation pages only the description. Every page uses
    the neutral colour and the "historical statistics, not a forecast" footer.
    Each embed fits Discord's limits on its own, so callers send one per message.

    Public — importable by scheduler and other bot adapters.
    """
    title = "\U0001f305 Morning Brief" if phase == "morning" else "\U0001f307 End-of-Day Brief"
    pages = brief_pages(brief)
    embeds: list[discord.Embed] = []
    for i, page in enumerate(pages):
        embed = discord.Embed(
            title=clip(title, TITLE_LIMIT) if i == 0 else None,
            description=page,
            color=BRIEF_COLOUR,
        )
        suffix = f" ({i + 1}/{len(pages)})" if len(pages) > 1 else ""
        embed.set_footer(text=BRIEF_FOOTER + suffix)
        embeds.append(embed)
    return embeds


# ---------------------------------------------------------------------------
# Legacy single-embed builder — kept for scheduler backward compat
# ---------------------------------------------------------------------------


def build_brief_embed(brief: BriefOutput, phase: str) -> discord.Embed:
    """Single-embed builder — kept for backward compatibility with scheduler.

    Prefer build_brief_embeds() for new callers.
    """
    return build_brief_embeds(brief, phase=phase)[0]
