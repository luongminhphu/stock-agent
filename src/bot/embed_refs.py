"""Structured references carried in bot embed footers (A-23).

Owner: bot segment. Embeds that a reaction can act on (✅ bought, 🔴 sold, ⏭️ ignore)
put the ticker and the watchlist alert id in the footer as machine-readable tokens,
e.g. ``ticker:HPG · alert:42``. The reaction listener reads only these tokens and never
guesses a ticker from free text, so a reaction on a digest or a brief cannot record a
decision for the wrong symbol.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_TICKER_RE = re.compile(r"(?:^|\s|·)ticker:([A-Z0-9]{2,10})(?=$|\s|·)")
_ALERT_RE = re.compile(r"(?:^|\s|·)alert:(\d+)(?=$|\s|·)")


@dataclass(frozen=True)
class EmbedRefs:
    ticker: str | None = None
    alert_id: int | None = None


def format_refs(*, ticker: str | None = None, alert_id: int | None = None) -> str:
    """Footer fragment for the given refs ('' when there is none)."""
    parts: list[str] = []
    if ticker:
        parts.append(f"ticker:{ticker.upper().strip()}")
    if alert_id:
        parts.append(f"alert:{int(alert_id)}")
    return " · ".join(parts)


def parse_refs(footer_text: str | None) -> EmbedRefs:
    if not footer_text:
        return EmbedRefs()
    t = _TICKER_RE.search(footer_text)
    a = _ALERT_RE.search(footer_text)
    return EmbedRefs(
        ticker=t.group(1) if t else None,
        alert_id=int(a.group(1)) if a else None,
    )


def refs_from_message(message: Any) -> EmbedRefs:
    """First embed footer carrying any ref wins; plain-text content is ignored."""
    for embed in getattr(message, "embeds", None) or []:
        footer = getattr(embed, "footer", None)
        refs = parse_refs(getattr(footer, "text", None))
        if refs.ticker or refs.alert_id is not None:
            return refs
    return EmbedRefs()
