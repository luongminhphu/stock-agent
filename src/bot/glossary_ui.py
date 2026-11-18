"""Glossary on Discord (step 3, PR 3D): terms footer, "📖 Giải thích" button, shared copy.

Owner: bot segment. Adapter only: terms, definitions and the explain level come from
``glossary.service.GlossaryService``; this module lays them out within Discord limits.

* ``annotate_embeds`` finds the glossary terms in each embed (title, description, field
  values) and appends one line to its footer, under the existing disclaimer:
  ``Thuật ngữ: Base rate · P10 / P90 · Drawdown`` (at most ``MAX_FOOTER_TERMS``; the footer
  stays <= 2048 and the embed <= 6000 characters). The summary stays the first thing shown.
* ``ExplainView`` / ``ExplainButton`` ("📖 Giải thích", owner-only through ``OwnerOnlyView``)
  answer with an ephemeral embed of the detected terms. Level-aware: at ``co_ban`` a
  ``chuyen_sau`` term shows its one-sentence definition only (the example is hidden); every
  other term shows definition + example. "Vì sao quan trọng" is shown by ``/hoi``.
* ``GlossaryGateway`` opens one short session per call (``platform.db.get_session``). Reading
  the index never fails a command: on a DB error it falls back to the hand-written seed.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Sequence
from typing import Any, Protocol

import discord

from src.bot.access import OwnerOnlyView
from src.bot.commands.stats_embeds import EMBED_TOTAL_LIMIT, FIELD_VALUE_LIMIT, clip
from src.bot.discord_helper import COLORS
from src.glossary.service import DEFAULT_LEVEL, GlossaryService, seed_index
from src.glossary.terms import AI_LABEL, GlossaryIndex, Level, Term
from src.platform.db import get_session
from src.platform.logging import get_logger

logger = get_logger(__name__)

TERMS_PREFIX = "Thuật ngữ: "
TERMS_SEPARATOR = " · "
MAX_FOOTER_TERMS = 6
MAX_EXPLAIN_TERMS = 10
FOOTER_LIMIT = 2048
FIELD_NAME_LIMIT = 256

EXPLAIN_LABEL = "📖 Giải thích"
EXPLAIN_TITLE = "📖 Giải thích thuật ngữ"
EXPLAIN_TIMEOUT = 30 * 60  # seconds; the brief view keeps its own (longer) timeout
EXPLAIN_EMPTY = "Không có thuật ngữ nào cần giải thích trong tin nhắn này."
EXPLAIN_FAILED = "Không tải được phần giải thích lúc này, thử lại sau."
EXAMPLE_PREFIX = "Ví dụ: "
WHY_NAME = "Vì sao quan trọng"

LEVEL_LABELS: dict[Level, str] = {"co_ban": "Cơ bản", "chuyen_sau": "Chuyên sâu"}
LEVEL_HINT = "đổi bằng /settings level"
BASIC_HIDDEN_NOTE = "ví dụ của thuật ngữ Chuyên sâu được ẩn"


class GlossaryPort(Protocol):
    """What the bot needs from the glossary (``GlossaryGateway``; a fake in tests)."""

    async def index(self) -> GlossaryIndex: ...

    async def get_level(self, user_id: str) -> Level: ...

    async def set_level(self, user_id: str, level: Level) -> Level: ...


class GlossaryGateway:
    """``GlossaryService`` behind one short session per call."""

    async def index(self) -> GlossaryIndex:
        """Seed + approved suggestions; the seed alone when the DB cannot be read."""
        try:
            async with get_session() as session:
                return await GlossaryService(session).index()
        except Exception as exc:  # noqa: BLE001 — a footer must never fail the command
            logger.warning("bot.glossary.index_fallback", error_type=type(exc).__name__)
            return seed_index()

    async def get_level(self, user_id: str) -> Level:
        async with get_session() as session:
            return await GlossaryService(session).get_level(user_id)

    async def set_level(self, user_id: str, level: Level) -> Level:
        async with get_session() as session:
            return await GlossaryService(session).set_level(user_id, level)


# ── detection + footer ───────────────────────────────────────────────────────


def embed_text(embed: discord.Embed) -> str:
    """Text the terms are looked for in: title, description and field values."""
    parts = [embed.title or "", embed.description or ""]
    parts += [str(f.value or "") for f in embed.fields]
    return "\n".join(p for p in parts if p)


def detect_terms(index: GlossaryIndex, embeds: Iterable[discord.Embed]) -> list[Term]:
    """Distinct terms in order of first appearance."""
    found: dict[str, Term] = {}
    for embed in embeds:
        for match in index.find(embed_text(embed)):
            if match.key in found:
                continue
            term = index.get(match.key)
            if term is not None:
                found[match.key] = term
    return list(found.values())


def terms_line(names: Sequence[str], total: int) -> str:
    more = f"{TERMS_SEPARATOR}…" if len(names) < total else ""
    return f"{TERMS_PREFIX}{TERMS_SEPARATOR.join(names)}{more}"


def add_terms_footer(embed: discord.Embed, terms: Sequence[Term]) -> None:
    """Append the terms line under the existing footer, dropping terms until it fits."""
    if not terms:
        return
    base = embed.footer.text or ""
    names = [t.term for t in terms]
    shown = names[:MAX_FOOTER_TERMS]
    while shown:
        line = terms_line(shown, len(names))
        text = f"{base}\n{line}" if base else line
        if len(text) <= FOOTER_LIMIT and len(embed) - len(base) + len(text) <= EMBED_TOTAL_LIMIT:
            embed.set_footer(text=text, icon_url=embed.footer.icon_url)
            return
        shown.pop()


def annotate_embeds(embeds: Sequence[discord.Embed], index: GlossaryIndex) -> tuple[str, ...]:
    """Add the terms footer to each embed; return the keys of every term found (for the button)."""
    keys: dict[str, None] = {}
    for embed in embeds:
        terms = detect_terms(index, [embed])
        add_terms_footer(embed, terms)
        keys.update(dict.fromkeys(t.key for t in terms))
    return tuple(keys)


# ── explanation embed ────────────────────────────────────────────────────────


def term_heading(term: Term) -> str:
    parts = [term.term]
    if term.level == "chuyen_sau":
        parts.append(LEVEL_LABELS["chuyen_sau"])
    if term.ai_explained:
        parts.append(AI_LABEL)
    return clip(" · ".join(parts), FIELD_NAME_LIMIT)


def explain_value(term: Term, level: Level) -> str:
    """Definition, plus the example unless a co_ban reader meets a chuyen_sau term."""
    lines = [term.definition]
    if level == "chuyen_sau" or term.level == "co_ban":
        lines.append(f"{EXAMPLE_PREFIX}{term.example}")
    return clip("\n".join(lines), FIELD_VALUE_LIMIT)


def build_explain_embed(terms: Sequence[Term], level: Level) -> discord.Embed:
    """Ephemeral answer of the "📖 Giải thích" button; always within Discord limits."""
    embed = discord.Embed(title=EXPLAIN_TITLE, color=COLORS.BLUE)
    footer = f"Cấp độ: {LEVEL_LABELS[level]} · {LEVEL_HINT}"
    if level == "co_ban" and any(t.level == "chuyen_sau" for t in terms):
        footer = f"Cấp độ: {LEVEL_LABELS[level]} ({BASIC_HIDDEN_NOTE}) · {LEVEL_HINT}"
    embed.set_footer(text=footer)
    if not terms:
        embed.description = EXPLAIN_EMPTY
        return embed
    shown = list(terms[:MAX_EXPLAIN_TERMS])
    for i, term in enumerate(shown):
        name, value = term_heading(term), explain_value(term, level)
        rest = len(terms) - i
        note = f"… còn {rest} thuật ngữ, tra từng thuật ngữ bằng /hoi."
        if len(embed) + len(name) + len(value) + len(note) > EMBED_TOTAL_LIMIT:
            embed.description = note
            break
        embed.add_field(name=name, value=value, inline=False)
    else:
        if len(terms) > len(shown):
            embed.description = f"… còn {len(terms) - len(shown)} thuật ngữ, tra bằng /hoi."
    return embed


async def _reply_ephemeral(
    interaction: discord.Interaction,
    *,
    embed: discord.Embed | None = None,
    content: str | None = None,
) -> None:
    kwargs: dict[str, Any] = {"ephemeral": True}
    if embed is not None:
        kwargs["embed"] = embed
    if content is not None:
        kwargs["content"] = content
    try:
        if interaction.response.is_done():
            await interaction.followup.send(**kwargs)
        else:
            await interaction.response.send_message(**kwargs)
    except discord.HTTPException as exc:
        logger.warning("bot.glossary.reply_failed", error_type=type(exc).__name__)


async def send_explanation(
    interaction: discord.Interaction, keys: Sequence[str], glossary: GlossaryPort
) -> None:
    """Ephemeral definitions of ``keys`` at the reader's level (generic text on failure)."""
    try:
        index = await glossary.index()
        try:
            level = await glossary.get_level(str(interaction.user.id))
        except Exception as exc:  # noqa: BLE001 — default level rather than no answer
            logger.warning("bot.glossary.level_fallback", error_type=type(exc).__name__)
            level = DEFAULT_LEVEL
        terms = [t for t in (index.get(k) for k in keys) if t is not None]
        embed = build_explain_embed(terms, level)
    except Exception as exc:  # noqa: BLE001 — never the exception text
        logger.error("bot.glossary.explain_failed", error_type=type(exc).__name__, exc_info=exc)
        await _reply_ephemeral(interaction, content=EXPLAIN_FAILED)
        return
    await _reply_ephemeral(interaction, embed=embed)


# ── button + view ────────────────────────────────────────────────────────────


class ExplainButton(discord.ui.Button[discord.ui.View]):
    """ "📖 Giải thích"; the owner check is the parent view's (``OwnerOnlyView``)."""

    def __init__(self, keys: Sequence[str], glossary: GlossaryPort) -> None:
        super().__init__(label=EXPLAIN_LABEL, style=discord.ButtonStyle.secondary)
        self.keys = tuple(keys)
        self._glossary = glossary

    async def callback(self, interaction: discord.Interaction) -> None:
        await send_explanation(interaction, self.keys, self._glossary)


class ExplainView(OwnerOnlyView):
    """A view with only the explain button; disabled on timeout."""

    def __init__(
        self, keys: Sequence[str], glossary: GlossaryPort, *, timeout: float = EXPLAIN_TIMEOUT
    ) -> None:
        super().__init__(timeout=timeout)
        self.message: Any | None = None
        self.add_item(ExplainButton(keys, glossary))

    async def on_timeout(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        if self.message is None:
            return
        # A deleted or no longer editable message has nothing left to disable.
        with contextlib.suppress(discord.HTTPException):
            await self.message.edit(view=self)


async def send_with_explain(
    interaction: discord.Interaction,
    embed: discord.Embed,
    keys: Sequence[str],
    glossary: GlossaryPort,
    *,
    ephemeral: bool = False,
) -> None:
    """Followup with the embed, plus the explain button when terms were found."""
    if not keys:
        await interaction.followup.send(embed=embed, ephemeral=ephemeral)
        return
    view = ExplainView(keys, glossary)
    view.message = await interaction.followup.send(
        embed=embed, view=view, ephemeral=ephemeral, wait=True
    )


__all__ = [
    "EXPLAIN_LABEL",
    "LEVEL_LABELS",
    "MAX_FOOTER_TERMS",
    "TERMS_PREFIX",
    "ExplainButton",
    "ExplainView",
    "GlossaryGateway",
    "GlossaryPort",
    "add_terms_footer",
    "annotate_embeds",
    "build_explain_embed",
    "detect_terms",
    "send_explanation",
    "send_with_explain",
]
