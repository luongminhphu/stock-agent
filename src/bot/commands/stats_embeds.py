"""Discord embeds for the statistics commands (/baserate, /drawdown, ... /breadth).

Owner: bot segment. Pure functions, no I/O, no business rules: every number and sentence
comes from a ``src.stats`` report (``plain_summary`` / ``detail_lines`` / ``warnings``) or from
an ``Unavailable`` reason. Layout (docs/plans/stats-features-step2.md):

    description  the plain summary (at most two sentences, checked by
                 ``stats.language.check_plain_language``) — always first
    fields       extra context (e.g. the condition), then the detail lines (n, period,
                 P10/P50/P90, baseline), then the caveats ("Lưu ý": n < 30, survivorship,
                 data warnings)
    footer       ``FOOTER``

Discord limits are enforced here so a long report never makes the send fail: field value
<= 1024, <= 25 fields, description <= 4096, whole embed <= 6000 characters. Caveats are
budgeted before detail lines, so they are never the part that gets cut.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import discord

from src.bot.discord_helper import COLORS
from src.stats.common import Unavailable
from src.stats.language import check_plain_language

FOOTER = "Thống kê lịch sử · không phải dự báo hay khuyến nghị"
UNAVAILABLE_PREFIX = "Chưa có dữ liệu: "
DETAIL_NAME = "Số liệu chi tiết"
DETAIL_MORE_NAME = "Số liệu chi tiết (tiếp)"
WARNINGS_NAME = "⚠️ Lưu ý"

TITLE_LIMIT = 256
DESCRIPTION_LIMIT = 4096
FIELD_NAME_LIMIT = 256
FIELD_VALUE_LIMIT = 1024
MAX_FIELDS = 25
EMBED_TOTAL_LIMIT = 6000
ELLIPSIS = "…"


class StatsReport(Protocol):
    """What every ``src.stats`` report exposes (two-layer output)."""

    def plain_summary(self) -> str: ...

    def detail_lines(self) -> list[str]: ...

    def warnings(self) -> list[str]: ...


def clip(text: str, limit: int) -> str:
    """``text`` cut to ``limit`` characters, ending with an ellipsis when cut."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: max(limit - len(ELLIPSIS), 0)].rstrip() + ELLIPSIS


def pack_lines(lines: Sequence[str], limit: int = FIELD_VALUE_LIMIT) -> list[str]:
    """Group bullet lines into chunks of at most ``limit`` characters (a line is never split
    across chunks; a single over-long line is clipped). Blank lines are dropped."""
    chunks: list[str] = []
    current = ""
    for raw in lines:
        if not raw.strip():
            continue
        line = clip(f"• {raw.strip()}", limit)
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= limit:
            current = candidate
        else:
            chunks.append(current)
            current = line
    if current:
        chunks.append(current)
    return chunks


def _more_note(hidden: int) -> str:
    return f"{ELLIPSIS} còn {hidden} dòng không hiển thị được trên Discord."


def _lines_in(chunk: str) -> int:
    return chunk.count("\n") + 1


def _warnings_value(warnings: Sequence[str]) -> str:
    """All caveats in one field; when they do not fit, the first ones plus a count."""
    items = [w.strip() for w in warnings if w.strip()]
    chunks = pack_lines(items)
    if len(chunks) <= 1:
        return chunks[0] if chunks else ""
    room = FIELD_VALUE_LIMIT - len(_more_note(len(items))) - 1
    kept = pack_lines(items, room)[0]
    return f"{kept}\n{_more_note(len(items) - _lines_in(kept))}"


def build_stats_embed(
    title: str,
    result: StatsReport | Unavailable,
    *,
    summary: str | None = None,
    context: Sequence[tuple[str, str]] = (),
) -> discord.Embed:
    """Embed for one statistics result.

    Args:
        title:   e.g. ``"Base rate · HPG"``.
        result:  a ``src.stats`` report, or ``Unavailable``.
        summary: the report's summary when the caller picks a variant (e.g. the Base rate
                 horizon); default ``result.plain_summary()``. Always re-checked by
                 ``check_plain_language`` (raises ``ForbiddenLanguageError``).
        context: extra ``(name, value)`` fields shown before the details (e.g. the condition).
    """
    title = clip(title, TITLE_LIMIT)
    fixed = [
        (clip(n, FIELD_NAME_LIMIT), clip(v, FIELD_VALUE_LIMIT))
        for n, v in context[: MAX_FIELDS - 2]
        if v.strip()
    ]
    if isinstance(result, Unavailable):
        embed = discord.Embed(
            title=title,
            description=clip(UNAVAILABLE_PREFIX + result.reason, DESCRIPTION_LIMIT),
            color=COLORS.GREY,
        )
        for name, value in fixed:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_footer(text=FOOTER)
        return embed

    text = check_plain_language(summary if summary is not None else result.plain_summary())
    description = clip(text, DESCRIPTION_LIMIT)
    warnings = _warnings_value(result.warnings())

    # Budget: title, summary, footer, context and caveats first; details get the rest.
    used = len(title) + len(description) + len(FOOTER) + sum(len(n) + len(v) for n, v in fixed)
    if warnings:
        used += len(WARNINGS_NAME) + len(warnings)
    slots = MAX_FIELDS - len(fixed) - (1 if warnings else 0)
    chunks = pack_lines(result.detail_lines())
    detail: list[tuple[str, str]] = []
    for i, chunk in enumerate(chunks):
        name = DETAIL_NAME if i == 0 else DETAIL_MORE_NAME
        if len(detail) < slots and used + len(name) + len(chunk) <= EMBED_TOTAL_LIMIT:
            detail.append((name, chunk))
            used += len(name) + len(chunk)
            continue
        # Out of room: say how many lines were left out, in the last field if it fits.
        note = _more_note(sum(_lines_in(c) for c in chunks[i:]))
        if detail and len(detail[-1][1]) + len(note) + 1 <= FIELD_VALUE_LIMIT:
            if used + len(note) + 1 <= EMBED_TOTAL_LIMIT:
                detail[-1] = (detail[-1][0], f"{detail[-1][1]}\n{note}")
        elif len(detail) < slots and used + len(name) + len(note) <= EMBED_TOTAL_LIMIT:
            detail.append((name, note))
        break

    embed = discord.Embed(title=title, description=description, color=COLORS.INFO)
    for name, value in [*fixed, *detail]:
        embed.add_field(name=name, value=value, inline=False)
    if warnings:
        embed.add_field(name=WARNINGS_NAME, value=warnings, inline=False)
    embed.set_footer(text=FOOTER)
    return embed


def build_stats_error_embed(title: str) -> discord.Embed:
    """Generic failure (never the exception text)."""
    embed = discord.Embed(
        title=clip(title, TITLE_LIMIT),
        description="Không tính được thống kê lúc này. Thử lại sau ít phút.",
        color=COLORS.ERROR,
    )
    embed.set_footer(text=FOOTER)
    return embed


__all__ = [
    "DETAIL_MORE_NAME",
    "DETAIL_NAME",
    "EMBED_TOTAL_LIMIT",
    "FIELD_VALUE_LIMIT",
    "FOOTER",
    "MAX_FIELDS",
    "UNAVAILABLE_PREFIX",
    "WARNINGS_NAME",
    "StatsReport",
    "build_stats_embed",
    "build_stats_error_embed",
    "clip",
    "pack_lines",
]
