"""Declarative conditions evaluated over a PriceFrame.

A condition is plain data (a Pydantic v2 discriminated union on ``type``), so it can come from
JSON, be stored and be shown back to the user. Nothing is ever ``eval``-ed.

Every ``evaluate`` returns a boolean Series on the frame's index whose value on day t depends
only on bars dated <= t (rolling windows, shift(+k), causal EWM, as-of joins on publication
dates). Days where an indicator is not yet defined (warm-up) are False.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from src.stats import _format as fmt
from src.stats.frame import PriceFrame
from src.stats.pit import PitFundamentals

Comparison = Literal["gte", "lte"]


@dataclass(frozen=True)
class EvalContext:
    """Extra inputs some conditions need: PIT fundamentals and a market index frame."""

    fundamentals: PitFundamentals | None = None
    market: PriceFrame | None = None


class ConditionError(ValueError):
    """The condition cannot be evaluated with the data given (e.g. no fundamentals)."""


class _Base(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        """``(raw boolean signal, defined mask)``; subclasses implement this."""
        raise NotImplementedError  # pragma: no cover

    def evaluate(self, frame: PriceFrame, ctx: EvalContext) -> pd.Series:
        """True where the condition holds; False where it does not or is not yet defined."""
        raw, defined = self.signal(frame, ctx)
        return (raw & defined).astype(bool)

    def label_vi(self) -> str:
        raise NotImplementedError  # pragma: no cover


def _compare(values: pd.Series, op: Comparison, threshold: float) -> tuple[pd.Series, pd.Series]:
    result = values >= threshold if op == "gte" else values <= threshold
    return result, values.notna()


def _cmp_vi(op: Comparison) -> str:
    return "từ" if op == "gte" else "không quá"


class Always(_Base):
    """Every session — the unconditional Base rate (episodes spaced one horizon apart)."""

    type: Literal["always"] = "always"

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        ones = pd.Series(True, index=frame.close.index)
        return ones, ones

    def label_vi(self) -> str:
        return "xét mọi phiên, không lọc điều kiện"


class PriceVsMA(_Base):
    """Close above/below its simple moving average over ``window`` sessions."""

    type: Literal["price_vs_ma"] = "price_vs_ma"
    window: int = Field(ge=2, le=500)
    side: Literal["above", "below"]

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        close = frame.close
        ma = close.rolling(self.window, min_periods=self.window).mean()
        result = close > ma if self.side == "above" else close < ma
        return result, ma.notna()

    def label_vi(self) -> str:
        where = "trên" if self.side == "above" else "dưới"
        return f"giá Close {where} MA{self.window}"


class ReturnOver(_Base):
    """Return over the last ``lookback`` sessions, ``close(t) / close(t - lookback) - 1``."""

    type: Literal["return_over"] = "return_over"
    lookback: int = Field(ge=1, le=500)
    op: Comparison
    threshold: float = Field(ge=-1.0, le=10.0)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        close = frame.close
        return _compare(close / close.shift(self.lookback) - 1.0, self.op, self.threshold)

    def label_vi(self) -> str:
        return (
            f"lợi nhuận {self.lookback} phiên gần nhất {_cmp_vi(self.op)} {fmt.pct(self.threshold)}"
        )


class DrawdownFromHigh(_Base):
    """Distance of the close from its highest close of the last ``window`` sessions.

    The value is <= 0; ``op="lte", threshold=-0.2`` means "at least 20% below the high".
    """

    type: Literal["drawdown_from_high"] = "drawdown_from_high"
    window: int = Field(default=250, ge=2, le=1000)
    op: Comparison
    threshold: float = Field(ge=-1.0, le=0.0)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        close = frame.close
        high = close.rolling(self.window, min_periods=self.window).max()
        return _compare(close / high - 1.0, self.op, self.threshold)

    def label_vi(self) -> str:
        depth = fmt.pct(-self.threshold, 0, signed=False)
        if self.op == "lte":
            return f"giá thấp hơn đỉnh {self.window} phiên từ {depth} trở lên"
        return f"giá cách đỉnh {self.window} phiên không quá {depth}"


class VolumeRatio(_Base):
    """Volume of day t divided by the average volume of the ``window`` sessions before t."""

    type: Literal["volume_ratio"] = "volume_ratio"
    window: int = Field(default=20, ge=2, le=250)
    op: Comparison
    threshold: float = Field(gt=0.0, le=100.0)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        volume = frame.volume
        avg = volume.shift(1).rolling(self.window, min_periods=self.window).mean()
        ratio = (volume / avg).where(avg > 0)
        return _compare(ratio, self.op, self.threshold)

    def label_vi(self) -> str:
        times = f"{self.threshold:g}".replace(".", ",")
        return f"khối lượng {_cmp_vi(self.op)} {times} lần trung bình {self.window} phiên trước đó"


class RsiBand(_Base):
    """Wilder RSI over ``window`` sessions inside ``[low, high]`` (inclusive)."""

    type: Literal["rsi_band"] = "rsi_band"
    window: int = Field(default=14, ge=2, le=100)
    low: float = Field(ge=0.0, le=100.0)
    high: float = Field(ge=0.0, le=100.0)

    @model_validator(mode="after")
    def _ordered(self) -> RsiBand:
        if self.low > self.high:
            raise ValueError("low must be <= high")
        return self

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        rsi = wilder_rsi(frame.close, self.window)
        return (rsi >= self.low) & (rsi <= self.high), rsi.notna()

    def label_vi(self) -> str:
        return f"RSI {self.window} phiên trong khoảng {self.low:g}–{self.high:g}"


def wilder_rsi(close: pd.Series, window: int) -> pd.Series:
    """Causal Wilder RSI (EWM with alpha = 1/window, no centring, first ``window`` days NaN)."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    alpha = 1.0 / window
    avg_gain = gain.ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    avg_loss = loss.ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    rs = avg_gain / avg_loss
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.where(avg_loss > 0, 100.0).where(avg_gain.notna())
    return rsi


class ValuationPercentile(_Base):
    """Rank of a published fundamental (e.g. P/E) among its own last ``lookback`` values.

    Uses point-in-time fundamentals only; needs at least ``min_history`` published values.
    """

    type: Literal["valuation_percentile"] = "valuation_percentile"
    field: Literal["pe", "pb"] = "pe"
    lookback: int = Field(default=20, ge=4, le=80)
    min_history: int = Field(default=8, ge=2, le=80)
    op: Comparison
    threshold: float = Field(ge=0.0, le=1.0)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        if ctx.fundamentals is None:
            raise ConditionError("valuation_percentile needs fundamentals")
        ranks = ctx.fundamentals.percentile_rank_series(
            self.field, frame.data.index, lookback=self.lookback, min_history=self.min_history
        )
        return _compare(ranks, self.op, self.threshold)

    def label_vi(self) -> str:
        name = "P/E" if self.field == "pe" else "P/B"
        share = fmt.pct(self.threshold, 0, signed=False)
        if self.op == "lte":
            return f"{name} thuộc nhóm {share} thấp nhất trong {self.lookback} quý gần nhất"
        return f"{name} cao hơn {share} số quý trong {self.lookback} quý gần nhất"


class MarketRegime(_Base):
    """The market index (``EvalContext.market``) closes above/below its MA."""

    type: Literal["market_regime"] = "market_regime"
    regime: Literal["above_ma", "below_ma"]
    window: int = Field(default=200, ge=2, le=500)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        if ctx.market is None:
            raise ConditionError("market_regime needs a market index frame")
        side: Literal["above", "below"] = "above" if self.regime == "above_ma" else "below"
        raw, defined = PriceVsMA(window=self.window, side=side).signal(ctx.market, ctx)
        # Tri-state (1 / 0 / NaN) then an as-of join: each day sees the latest index state
        # dated on or before it, never a later one.
        state = raw.astype(float).where(defined)
        union = state.index.union(frame.data.index)
        aligned = state.reindex(union).ffill().reindex(frame.data.index)
        return aligned == 1.0, aligned.notna()

    def label_vi(self) -> str:
        where = "trên" if self.regime == "above_ma" else "dưới"
        return f"VN-Index {where} MA{self.window}"


class And(_Base):
    """All conditions hold; defined only where every child is defined."""

    type: Literal["and"] = "and"
    conditions: list[Condition] = Field(min_length=1, max_length=10)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        raw = pd.Series(True, index=frame.data.index)
        defined = pd.Series(True, index=frame.data.index)
        for c in self.conditions:
            r, d = c.signal(frame, ctx)
            raw &= r & d
            defined &= d
        return raw, defined

    def label_vi(self) -> str:
        return " và ".join(c.label_vi() for c in self.conditions)


class Or(_Base):
    """Any condition holds; defined only where every child is defined."""

    type: Literal["or"] = "or"
    conditions: list[Condition] = Field(min_length=1, max_length=10)

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        raw = pd.Series(False, index=frame.data.index)
        defined = pd.Series(True, index=frame.data.index)
        for c in self.conditions:
            r, d = c.signal(frame, ctx)
            raw |= r & d
            defined &= d
        return raw, defined

    def label_vi(self) -> str:
        return " hoặc ".join(f"({c.label_vi()})" for c in self.conditions)


class Not(_Base):
    """Negation; warm-up days of the inner condition stay undefined (False)."""

    type: Literal["not"] = "not"
    condition: Condition

    def signal(self, frame: PriceFrame, ctx: EvalContext) -> tuple[pd.Series, pd.Series]:
        raw, defined = self.condition.signal(frame, ctx)
        return ~(raw & defined), defined

    def label_vi(self) -> str:
        return f"không phải ({self.condition.label_vi()})"


Condition = Annotated[
    Always
    | PriceVsMA
    | ReturnOver
    | DrawdownFromHigh
    | VolumeRatio
    | RsiBand
    | ValuationPercentile
    | MarketRegime
    | And
    | Or
    | Not,
    Field(discriminator="type"),
]

for _model in (And, Or, Not):
    _model.model_rebuild()

CONDITION_ADAPTER: TypeAdapter[Condition] = TypeAdapter(Condition)


def parse_condition(payload: str | bytes | dict[str, Any]) -> Condition:
    """Validate a condition from JSON text or a decoded dict (raises ``ValidationError``)."""
    if isinstance(payload, str | bytes):
        return CONDITION_ADAPTER.validate_json(payload)
    return CONDITION_ADAPTER.validate_python(payload)


def condition_to_json(condition: Condition) -> str:
    return CONDITION_ADAPTER.dump_json(condition).decode()
