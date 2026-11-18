"""Vietnamese number/date formatting shared by user-facing strings in the stats segment.

Decimal comma (``2,5%``) keeps a period free to end sentences, and negative numbers use the
typographic minus ``−`` (U+2212) like the rest of the UI.
"""

from __future__ import annotations

from datetime import date

MINUS = "−"


def pct(x: float, digits: int = 1, *, signed: bool = True) -> str:
    """``0.0234 -> "+2,3%"``, ``-0.05 -> "−5,0%"``."""
    value = abs(x) * 100
    body = f"{value:.{digits}f}".replace(".", ",")
    if not signed:
        return f"{body}%"
    if round(value, digits) == 0:
        return f"{body}%"
    return f"{'+' if x > 0 else MINUS}{body}%"


def month(d: date) -> str:
    return f"{d.month:02d}/{d.year}"


def day(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def horizon_label(sessions: int) -> str:
    """Plain label for a horizon given in trading sessions."""
    named = {5: "1 tuần", 20: "1 tháng", 60: "3 tháng", 120: "6 tháng", 250: "1 năm"}
    return named.get(sessions, f"{sessions} phiên")


def count(n: int) -> str:
    """Integer with the Vietnamese thousands separator: ``1965 -> "1.965"``."""
    return f"{n:,}".replace(",", ".")
