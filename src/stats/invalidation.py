"""Quantitative invalidation rules: a ``stats.conditions`` Condition plus a label.

A rule is only data: ``condition`` must validate as one of the ``Condition`` models (price vs
MA, return, drawdown, volume ratio, RSI band, valuation percentile, market regime and their
And/Or/Not). Free text ("khi câu chuyện thay đổi") cannot be a rule: there is no field for it
(``extra="forbid"``) and the label is only a name.

``evaluate`` uses data dated on or before ``as_of`` only: ``triggered`` comes from
``Condition.evaluate`` (the same code as the engine); the reading (current value vs threshold)
is computed alongside for display.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.stats import _format as fmt
from src.stats.common import number, summary, truncate
from src.stats.conditions import (
    And,
    Condition,
    DrawdownFromHigh,
    EvalContext,
    MarketRegime,
    Not,
    Or,
    PriceVsMA,
    ReturnOver,
    RsiBand,
    ValuationPercentile,
    VolumeRatio,
    wilder_rsi,
)
from src.stats.frame import PriceFrame
from src.stats.language import check_plain_language


class InvalidationRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1, max_length=200)
    condition: Condition

    @field_validator("label")
    @classmethod
    def _plain(cls, v: str) -> str:
        return check_plain_language(v.strip())


class ConditionReading(BaseModel):
    """Value of a leaf condition on the evaluation day and the threshold it is compared with."""

    model_config = ConfigDict(frozen=True)

    label: str
    holds: bool
    value: float | None = None
    threshold: float | None = None
    low: float | None = None
    high: float | None = None
    is_percent: bool = False
    is_price: bool = False
    parts: list[ConditionReading] = Field(default_factory=list)

    def text(self) -> str:
        if self.value is None:
            return self.label
        f = fmt.pct if self.is_percent else _price if self.is_price else number
        if self.low is not None and self.high is not None:
            return (
                f"{self.label}: hiện tại {number(self.value, 1)}, khoảng {self.low:g}–{self.high:g}"
            )
        thr = f" so với ngưỡng {f(self.threshold)}" if self.threshold is not None else ""
        return f"{self.label}: hiện tại {f(self.value)}{thr}"


class InvalidationStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    as_of: date
    triggered: bool
    defined: bool
    reading: ConditionReading
    last_true: date | None
    n_sessions: int

    def plain_summary(self) -> str:
        day = fmt.day(self.as_of)
        if not self.defined:
            return summary(f"Ngày {day}, chưa đủ dữ liệu để kiểm tra điều kiện “{self.label}”.")
        state = "đang xảy ra" if self.triggered else "chưa xảy ra"
        first = f"Ngày {day}, điều kiện “{self.label}” {state} ({self.reading.text()})."
        if self.triggered:
            second = ""
        elif self.last_true is None:
            second = f"Trong {fmt.count(self.n_sessions)} phiên dữ liệu chưa lần nào xảy ra."
        else:
            second = f"Lần gần nhất xảy ra là ngày {fmt.day(self.last_true)}."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = [self.reading.text() + "."]
        lines.extend(f"{p.text()} ({'đúng' if p.holds else 'chưa'})." for p in self.reading.parts)
        return lines

    def warnings(self) -> list[str]:
        return []


def _price(v: float | None) -> str:
    return "—" if v is None else fmt.count(round(v))


def _last(s: pd.Series) -> float | None:
    v = float(s.iloc[-1]) if len(s) else float("nan")
    return v if np.isfinite(v) else None


def read_condition(c: Condition, frame: PriceFrame, ctx: EvalContext) -> ConditionReading:
    """Reading on the last row of ``frame`` (callers truncate the frame first)."""
    holds = bool(c.evaluate(frame, ctx).iloc[-1]) if len(frame) else False
    label = c.label_vi()
    close = frame.close
    if isinstance(c, PriceVsMA):
        ma = close.rolling(c.window, min_periods=c.window).mean()
        return ConditionReading(
            label=label, holds=holds, value=_last(close), threshold=_last(ma), is_price=True
        )
    if isinstance(c, ReturnOver):
        ret = close / close.shift(c.lookback) - 1.0
        return ConditionReading(
            label=label, holds=holds, value=_last(ret), threshold=c.threshold, is_percent=True
        )
    if isinstance(c, DrawdownFromHigh):
        dd = close / close.rolling(c.window, min_periods=c.window).max() - 1.0
        return ConditionReading(
            label=label, holds=holds, value=_last(dd), threshold=c.threshold, is_percent=True
        )
    if isinstance(c, VolumeRatio):
        avg = frame.volume.shift(1).rolling(c.window, min_periods=c.window).mean()
        ratio = (frame.volume / avg).where(avg > 0)
        return ConditionReading(label=label, holds=holds, value=_last(ratio), threshold=c.threshold)
    if isinstance(c, RsiBand):
        rsi = wilder_rsi(close, c.window)
        return ConditionReading(label=label, holds=holds, value=_last(rsi), low=c.low, high=c.high)
    if isinstance(c, ValuationPercentile):
        value = None
        if ctx.fundamentals is not None:
            ranks = ctx.fundamentals.percentile_rank_series(
                c.field, frame.data.index, lookback=c.lookback, min_history=c.min_history
            )
            value = _last(ranks)
        return ConditionReading(
            label=label, holds=holds, value=value, threshold=c.threshold, is_percent=True
        )
    if isinstance(c, MarketRegime):
        m = ctx.market
        if m is None or len(m) == 0:
            return ConditionReading(label=label, holds=holds)
        ma = m.close.rolling(c.window, min_periods=c.window).mean()
        return ConditionReading(
            label=label, holds=holds, value=_last(m.close), threshold=_last(ma), is_price=True
        )
    if isinstance(c, And | Or):
        parts = [read_condition(p, frame, ctx) for p in c.conditions]
        return ConditionReading(label=label, holds=holds, parts=parts)
    if isinstance(c, Not):
        return ConditionReading(
            label=label, holds=holds, parts=[read_condition(c.condition, frame, ctx)]
        )
    raise TypeError(f"unsupported condition {type(c).__name__}")  # pragma: no cover


def evaluate(
    rule: InvalidationRule,
    frame: PriceFrame,
    ctx: EvalContext | None = None,
    as_of: date | None = None,
) -> InvalidationStatus:
    """Is the rule's condition true on ``as_of`` (default: the last session)?"""
    ctx = ctx or EvalContext()
    f = truncate(frame, as_of)
    if len(f) == 0:
        raise ValueError(f"no price data for {frame.ticker} on or before {as_of}")
    last_day = f.data.index[-1].date()
    if ctx.market is not None:
        ctx = replace(ctx, market=ctx.market.until(last_day))
    raw, defined = rule.condition.signal(f, ctx)
    held = (raw & defined).astype(bool)
    true_days = held[held].index
    reading = read_condition(rule.condition, f, ctx)
    return InvalidationStatus(
        label=rule.label,
        as_of=last_day,
        triggered=bool(held.iloc[-1]),
        defined=bool(defined.iloc[-1]),
        reading=reading,
        last_true=true_days[-1].date() if len(true_days) else None,
        n_sessions=len(f),
    )
