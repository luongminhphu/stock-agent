"""The briefing's extremes section, worded from ``stats.extremes.ExtremesReport``.

Owner: briefing segment.

PR 2F (owner direction 18/11/2026): the brief mentions only metrics whose latest value is
<= P5 or >= P95 of their own history (point in time, computed by ``market.StatsService``).
Each line carries the value, how often history was as extreme (a frequency, "x/n phiên"),
n and the data period. Nothing extreme -> the single sentence ``NO_EXTREMES``.
"""

from __future__ import annotations

from typing import Any

from src.stats.common import number
from src.stats.extremes import ExtremeItem, ExtremesReport

NO_EXTREMES = "Không có chỉ số nào ở mức cực đoan so với lịch sử."
UNAVAILABLE = "Chưa kiểm tra được chỉ số cực đoan vì thiếu dữ liệu giá."

_MARKET_SYMBOL = "VNINDEX"
_MARKET_LABEL = "VN-Index"


def _count(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _display_name(name: str) -> str:
    ticker, sep, metric = name.partition(": ")
    if not sep:
        return name
    return f"{_MARKET_LABEL if ticker == _MARKET_SYMBOL else ticker} {metric}"


def _ticker(name: str) -> str:
    ticker, sep, _ = name.partition(": ")
    return ticker if sep else ""


def _value(item: ExtremeItem) -> str:
    if not item.is_percent:
        return f"{number(item.value)} lần"
    signed = "lợi nhuận" in item.name and round(item.value * 100, 1) > 0
    return f"{'+' if signed else ''}{number(item.value * 100, 1)}%"


def _frequency(item: ExtremeItem) -> str:
    """Exact count from the rank: ``percentile`` is the share of history <= the latest value."""
    at_or_below = round(item.percentile * item.n)
    span = f"{_count(item.n)} phiên {item.period.text()}"
    if item.side == "low":
        if at_or_below <= 1:
            return f"thấp nhất trong {span}"
        return f"chỉ {_count(at_or_below)}/{span} ở mức này hoặc thấp hơn"
    above = item.n - at_or_below
    if above <= 0:
        return f"cao nhất trong {span}"
    return f"chỉ {_count(above)}/{span} cao hơn mức này"


def extreme_line(item: ExtremeItem) -> str:
    """``"VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên từ ... ở mức này hoặc thấp hơn."``"""
    band = f"≤P{5:g}" if item.side == "low" else f"≥P{95:g}"
    return f"{_display_name(item.name)} {_value(item)}: {_frequency(item)} ({band})."


def extreme_lines(report: ExtremesReport) -> list[str]:
    return [extreme_line(i) for i in report.items]


def headline(report: ExtremesReport) -> str:
    """Deterministic headline (used when the AI text is missing or rejected)."""
    if not report.items:
        return NO_EXTREMES
    return (
        f"{len(report.items)}/{report.n_checked} chỉ số đang ở mức cực đoan so với lịch sử "
        "của chính nó"
    )


def facts_for_ai(report: ExtremesReport, phase: str) -> dict[str, Any]:
    """Plain data for ``BriefingAgent.explain_extremes`` (str / number values only)."""
    return {
        "phase": phase,
        "n_checked": report.n_checked,
        "items": [
            {
                "ticker": _ticker(i.name),
                "metric": _display_name(i.name),
                "value": _value(i),
                "side": "thấp" if i.side == "low" else "cao",
                "frequency": _frequency(i),
                "n": i.n,
                "period": i.period.text(),
                "line": extreme_line(i),
            }
            for i in report.items
        ],
    }
