"""Result types of the engine and their two-layer Vietnamese wording.

Layer 1: ``ConditionalReturns.plain_summary()``, at most two sentences, frequency first
("29/47 lần giá cao hơn sau 1 tháng"), never a forecast. Layer 2: ``detail_lines()`` and the
numeric fields. Percentiles use ``numpy.percentile`` with ``method="linear"`` (numpy's
default, Hyndman & Fan type 7). A "hit" is a strictly positive return.
"""

from __future__ import annotations

from datetime import date
from typing import Final

import numpy as np
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.conditions import Condition
from src.stats.language import check_plain_language

PERCENTILE_METHOD: Final = "linear"
SMALL_SAMPLE = 30
MAIN_HORIZON = 20
SURVIVORSHIP_WARNING = "Chỉ gồm mã đang niêm yết, kết quả có thể đẹp hơn thực tế."


class Distribution(BaseModel):
    """Summary of a set of returns (fractions, 0.05 = +5%)."""

    model_config = ConfigDict(frozen=True)

    n: int
    hits: int
    hit_rate: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None

    @classmethod
    def from_returns(cls, returns: np.ndarray) -> Distribution:
        arr = np.asarray(returns, dtype=float)
        n = int(arr.size)
        if n == 0:
            return cls(n=0, hits=0, hit_rate=None, p10=None, p50=None, p90=None, mean=None)
        p10, p50, p90 = np.percentile(arr, [10, 50, 90], method=PERCENTILE_METHOD)
        hits = int(np.count_nonzero(arr > 0))
        return cls(
            n=n,
            hits=hits,
            hit_rate=hits / n,
            p10=float(p10),
            p50=float(p50),
            p90=float(p90),
            mean=float(arr.mean()),
        )


class HorizonStats(BaseModel):
    """Statistics of one horizon (trading sessions): episodes vs the unconditional baseline.

    ``n_episodes`` counts independent (non-overlapping) episodes, ``n_days`` every day the
    condition held with a known outcome. ``baseline.n`` counts days (overlapping windows).
    """

    model_config = ConfigDict(frozen=True)

    horizon: int
    n_episodes: int
    n_days: int
    hits: int
    hit_rate: float | None
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None
    baseline: Distribution
    diff_p50: float | None
    diff_hit_rate: float | None
    small_sample: bool
    period_start: date | None
    period_end: date | None

    @classmethod
    def build(
        cls,
        horizon: int,
        episodes: np.ndarray,
        n_days: int,
        baseline: np.ndarray,
        period: tuple[date | None, date | None],
    ) -> HorizonStats:
        ep = Distribution.from_returns(episodes)
        base = Distribution.from_returns(baseline)
        return cls(
            horizon=horizon,
            n_episodes=ep.n,
            n_days=n_days,
            hits=ep.hits,
            hit_rate=ep.hit_rate,
            p10=ep.p10,
            p50=ep.p50,
            p90=ep.p90,
            mean=ep.mean,
            baseline=base,
            diff_p50=_diff(ep.p50, base.p50),
            diff_hit_rate=_diff(ep.hit_rate, base.hit_rate),
            small_sample=ep.n < SMALL_SAMPLE,
            period_start=period[0],
            period_end=period[1],
        )

    @property
    def label(self) -> str:
        return fmt.horizon_label(self.horizon)

    @property
    def hits_text(self) -> str:
        """Frequency wording, e.g. ``"29/47 lần giá cao hơn sau 1 tháng"``."""
        return (
            f"{fmt.count(self.hits)}/{fmt.count(self.n_episodes)} lần giá cao hơn sau {self.label}"
        )

    def detail_line(self) -> str:
        if self.n_episodes == 0 or self.p10 is None or self.p50 is None or self.p90 is None:
            return f"Sau {self.label}: chưa có lần nào đủ dữ liệu."
        base = self.baseline
        line = (
            f"Sau {self.label} ({self.horizon} phiên): {fmt.count(self.hits)}/{fmt.count(self.n_episodes)} lần giá "
            f"cao hơn ({fmt.pct(self.hit_rate or 0.0, 0, signed=False)}); P10 {fmt.pct(self.p10)}, "
            f"P50 {fmt.pct(self.p50)}, P90 {fmt.pct(self.p90)}; mọi ngày cùng giai đoạn: "
            f"{fmt.count(base.hits)}/{fmt.count(base.n)} ngày giá cao hơn, P50 {fmt.pct(base.p50 or 0.0)}"
        )
        if self.small_sample:
            line += f"; chỉ {self.n_episodes} lần, dưới {SMALL_SAMPLE} nên kém tin cậy"
        return line


def _diff(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


class ConditionalReturns(BaseModel):
    """Full engine output for one target (ticker or universe) and one condition."""

    model_config = ConfigDict(frozen=True)

    target: str
    is_universe: bool
    tickers: list[str]
    missing_tickers: list[str]
    condition: Condition
    condition_label: str
    horizons: list[HorizonStats]
    n_episodes_by_ticker: dict[str, dict[int, int]]
    survivorship_bias: bool
    data_warnings: list[str]
    percentile_method: str = PERCENTILE_METHOD

    def horizon(self, sessions: int) -> HorizonStats:
        for h in self.horizons:
            if h.horizon == sessions:
                return h
        raise KeyError(sessions)

    def _main(self, sessions: int | None) -> HorizonStats:
        if sessions is not None:
            return self.horizon(sessions)
        by = {h.horizon: h for h in self.horizons}
        return by.get(MAIN_HORIZON, self.horizons[0])

    def plain_summary(self, horizon: int | None = None) -> str:
        """At most two plain Vietnamese sentences for one horizon (default 20 sessions)."""
        h = self._main(horizon)
        where = f"trong rổ {self.target}" if self.is_universe else f"với {self.target}"
        if h.period_start is None or h.period_end is None:
            text = f"Chưa đủ dữ liệu để thống kê {where} khi {self.condition_label} sau {h.label}."
            return check_plain_language(text)
        period = f"Từ {fmt.month(h.period_start)} đến {fmt.month(h.period_end)}"
        if h.n_episodes == 0 or h.p50 is None:
            first = (
                f"{period}, {where}, chưa có lần nào {self.condition_label} "
                f"mà đã biết kết quả sau {h.label}."
            )
        else:
            first = (
                f"{period}, {where}, khi {self.condition_label}: {h.hits_text} "
                f"(mức giữa {fmt.pct(h.p50)})."
            )
        base = h.baseline
        second = (
            f"Tính mọi ngày cùng giai đoạn thì {fmt.count(base.hits)}/{fmt.count(base.n)} "
            "ngày giá cao hơn"
        )
        if base.hit_rate is not None:
            second += f" ({fmt.pct(base.hit_rate, 0, signed=False)})"
        if 0 < h.n_episodes < SMALL_SAMPLE:
            second += f"; chỉ có {h.n_episodes} lần nên kết quả kém tin cậy"
        return check_plain_language(f"{first} {second}.")

    def detail_lines(self) -> list[str]:
        return [h.detail_line() for h in self.horizons]

    def warnings(self) -> list[str]:
        """Caveats to show with the numbers (Vietnamese)."""
        out: list[str] = []
        if self.survivorship_bias:
            out.append(SURVIVORSHIP_WARNING)
        if any(h.small_sample for h in self.horizons):
            out.append(f"Mốc có dưới {SMALL_SAMPLE} lần là mẫu nhỏ, kết quả kém tin cậy.")
        if self.missing_tickers:
            out.append(f"Thiếu dữ liệu giá: {', '.join(self.missing_tickers)}.")
        out.extend(self.data_warnings)
        return out
