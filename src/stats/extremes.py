"""Which metrics sit at an extreme of their own history today (for the briefing).

For each named series, history = finite values dated on or before ``as_of`` (point in time);
the latest one is reported only if it is <= P5 or >= P95 of that history (``numpy.percentile``,
linear, latest value included). Series with fewer than ``min_history`` values are skipped and
listed, never reported.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import Period, number, percentile_rank, summary
from src.stats.report import PERCENTILE_METHOD, SMALL_SAMPLE

DEFAULT_LOW = 5.0
DEFAULT_HIGH = 95.0


class ExtremeItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    value: float
    side: Literal["low", "high"]
    percentile: float
    p_low: float
    p_high: float
    n: int
    period: Period
    is_percent: bool = False

    def text(self) -> str:
        v = fmt.pct(self.value) if self.is_percent else number(self.value)
        where = "thấp" if self.side == "low" else "cao"
        return (
            f"{self.name} {v}, thuộc nhóm {where} nhất (percentile "
            f"{fmt.pct(self.percentile, 0, signed=False)}) trong {fmt.count(self.n)} giá trị "
            f"{self.period.text()}"
        )


class ExtremesReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    as_of: date | None
    low: float
    high: float
    n_checked: int
    items: list[ExtremeItem]
    skipped: list[str]

    def plain_summary(self) -> str:
        if not self.items:
            return summary(
                f"Không chỉ số nào trong {self.n_checked} chỉ số đang ở mức cực đoan "
                f"(≤P{self.low:g} hoặc ≥P{self.high:g}) so với lịch sử của chính nó."
            )
        first = (
            f"{len(self.items)}/{self.n_checked} chỉ số đang ở mức cực đoan (≤P{self.low:g} hoặc "
            f"≥P{self.high:g}) so với lịch sử của chính nó."
        )
        second = "; ".join(i.text() for i in self.items[:3])
        if len(self.items) > 3:
            second += f"; và {len(self.items) - 3} chỉ số khác"
        return summary(first, second[:1].upper() + second[1:] + ".")

    def detail_lines(self) -> list[str]:
        lines = [f"{i.text()}." for i in self.items]
        if self.skipped:
            lines.append(
                f"Bỏ qua vì lịch sử dưới {SMALL_SAMPLE} giá trị: {', '.join(self.skipped)}."
            )
        return lines

    def warnings(self) -> list[str]:
        return []


def find_extremes(
    series: Mapping[str, pd.Series],
    *,
    as_of: date | None = None,
    low: float = DEFAULT_LOW,
    high: float = DEFAULT_HIGH,
    min_history: int = SMALL_SAMPLE,
    percent: Collection[str] = (),
) -> ExtremesReport:
    """Metrics whose latest value (<= ``as_of``) is at or beyond P``low``/P``high``."""
    if not 0 <= low < high <= 100:
        raise ValueError("need 0 <= low < high <= 100")
    items: list[ExtremeItem] = []
    skipped: list[str] = []
    for name, s in series.items():
        hist = s.dropna().sort_index()
        if as_of is not None:
            hist = hist.loc[: pd.Timestamp(as_of)]
        values = hist.to_numpy(dtype=float)
        values = values[np.isfinite(values)]
        if len(values) < min_history:
            skipped.append(name)
            continue
        latest = float(values[-1])
        p_low, p_high = np.percentile(values, [low, high], method=PERCENTILE_METHOD)
        side: Literal["low", "high"] | None = (
            "low" if latest <= p_low else "high" if latest >= p_high else None
        )
        if side is None:
            continue
        period = Period.of(hist.index)
        assert period is not None
        items.append(
            ExtremeItem(
                name=name,
                value=latest,
                side=side,
                percentile=percentile_rank(values, latest) or 0.0,
                p_low=float(p_low),
                p_high=float(p_high),
                n=len(values),
                period=period,
                is_percent=name in percent,
            )
        )
    items.sort(key=lambda i: min(i.percentile, 1 - i.percentile))
    return ExtremesReport(
        as_of=as_of, low=low, high=high, n_checked=len(series), items=items, skipped=skipped
    )
