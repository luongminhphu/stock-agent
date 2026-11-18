"""Briefing formatter — converts BriefOutput to human-readable strings.

Owner: briefing segment.
Callers: bot adapters, API response builders.

This module knows Discord markdown but NOT Discord SDK.
It returns plain strings; bot/api layers decide how to send them.

PR 2F: a brief renders the title, the headline, the AI (or deterministic) summary and the
extremes section only. The verdict-era fields of ``BriefOutput`` (sentiment label, ticker
bullish/bearish signals, prioritized actions, watchlist alerts, key movers, portfolio
summary) are kept for old snapshots but never rendered.
"""

from __future__ import annotations

import re

from src.ai.schemas import BriefOutput

EXTREMES_HEADER = "Chỉ số ở mức cực đoan so với lịch sử"

# Safe limit per Discord embed description (Discord max is 4096)
_DISCORD_PAGE_LIMIT = 4000
_DEFAULT_CHAR_LIMIT = _DISCORD_PAGE_LIMIT - 96


def _inline(text: str) -> str:
    return re.sub(r"(?<!\n)\n(?!\n)", " ", text).strip()


def _build_sections(brief: BriefOutput, brief_type: str) -> list[list[str]]:
    # Giữ nguyên label caller truyền ("EOD Brief" không được title() thành "Eod Brief");
    # chỉ capitalize khi label toàn chữ thường (default "brief").
    display_type = brief_type if brief_type != brief_type.lower() else brief_type.title()
    header: list[str] = [f"**\U0001f4c8 {display_type}**"]
    if brief.headline:
        header += ["", f"**{_inline(brief.headline)}**"]
    if brief.summary:
        header += ["", _inline(brief.summary)]

    sections: list[list[str]] = [header]
    if brief.extremes:
        block = ["", f"**\U0001f4cf {EXTREMES_HEADER}**"]
        block += [f"\u2022 {_inline(line)}" for line in brief.extremes]
        sections.append(block)
    return sections


def build_brief_pages(
    brief: BriefOutput,
    brief_type: str = "brief",
    page_limit: int = _DISCORD_PAGE_LIMIT,
) -> list[str]:
    """Pack brief sections into Discord-safe pages (each ≤ page_limit chars).

    Sections are never dropped — if a section overflows the current page it
    starts a new one.  Each section that is itself longer than page_limit is
    hard-split at page_limit as a last resort.

    Returns a list of at least one non-empty string.
    """
    sections = _build_sections(brief, brief_type)
    pages: list[str] = []
    current_lines: list[str] = []

    for section in sections:
        section_text = "\n".join(section)

        # Section alone exceeds limit — hard-split as last resort
        if len(section_text) > page_limit:
            # Flush current page first
            if current_lines:
                pages.append("\n".join(current_lines))
                current_lines = []
            # Chunk the oversized section
            while section_text:
                pages.append(section_text[:page_limit])
                section_text = section_text[page_limit:]
            continue

        candidate = "\n".join(current_lines + section)
        if current_lines and len(candidate) > page_limit:
            # Flush and start fresh page with this section
            pages.append("\n".join(current_lines))
            current_lines = list(section)
        else:
            current_lines += section

    if current_lines:
        pages.append("\n".join(current_lines))

    return pages or [""]


def format_brief(
    brief: BriefOutput,
    brief_type: str = "brief",
    char_limit: int = _DEFAULT_CHAR_LIMIT,
) -> str:
    """Single-string formatter — kept for backward compat (API/dashboard callers).

    Sections that fit within char_limit are included; excess sections are noted.
    For multi-embed Discord output use build_brief_pages() instead.
    """
    sections = _build_sections(brief, brief_type)

    assembled: list[str] = []
    dropped = 0

    for i, section in enumerate(sections):
        candidate = "\n".join(assembled + section)
        if i == 0 or len(candidate) <= char_limit:
            assembled += section
        else:
            dropped += 1

    if dropped:
        notice = f"\n_{dropped} section(s) không hiển thị do giới hạn Discord (4096 ký tự)._"
        assembled.append(notice)

    return "\n".join(assembled)


def format_morning_brief(brief: BriefOutput) -> str:
    return format_brief(brief, brief_type="Morning Brief")


def format_eod_brief(brief: BriefOutput) -> str:
    return format_brief(brief, brief_type="EOD Brief")
