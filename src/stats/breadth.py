"""Market breadth over a basket of tickers, per day, and how today compares with history.

Per ticker (causal, on its own sessions): close > MA50 / MA200 (only once the MA is defined),
advance / decline vs its previous session, new 52-week high / low = close equal to the max / min
of its last 250 sessions (only once 250 sessions exist). Per day, counts are taken over the
tickers that traded that day. Shares use the tickers whose MA is defined as denominator.

The current percentile of each daily measure is the share of days up to ``as_of`` with a value
<= today's. Baskets contain listed tickers only, so results carry ``survivorship_bias``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import Period, percentile_rank, small_sample_warning, summary, truncate
from src.stats.frame import PriceFrame
from src.stats.report import SURVIVORSHIP_WARNING

HIGH_LOW_WINDOW = 250
MEASURES: tuple[str, ...] = ("pct_above_ma50", "pct_above_ma200", "advance_decline")


class BreadthDay(BaseModel):
    model_config = ConfigDict(frozen=True)

    day: date
    n_tickers: int
    above_ma50: int
    n_ma50: int
    above_ma200: int
    n_ma200: int
    advances: int
    declines: int
    new_highs: int
    new_lows: int

    @property
    def pct_above_ma50(self) -> float | None:
        return self.above_ma50 / self.n_ma50 if self.n_ma50 else None

    @property
    def pct_above_ma200(self) -> float | None:
        return self.above_ma200 / self.n_ma200 if self.n_ma200 else None


class BreadthReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    universe: str
    tickers: list[str]
    period: Period
    n_days: int
    today: BreadthDay
    percentiles: dict[str, float | None]
    survivorship_bias: bool = True

    def plain_summary(self) -> str:
        t = self.today
        pct50 = self.percentiles.get("pct_above_ma50")
        if t.pct_above_ma50 is None or pct50 is None:
            first = (
                f"Ngày {fmt.day(t.day)}, trong rổ {self.universe} có {t.advances} mã tăng và "
                f"{t.declines} mã giảm; chưa đủ dữ liệu để tính tỷ lệ mã trên MA50."
            )
        else:
            first = (
                f"Ngày {fmt.day(t.day)}, {t.above_ma50}/{t.n_ma50} mã trong rổ {self.universe} có "
                f"giá Close trên MA50 ({fmt.pct(t.pct_above_ma50, 0, signed=False)}), cao hơn hoặc "
                f"bằng {fmt.pct(pct50, 0, signed=False)} số phiên {self.period.text()}; "
                f"{t.advances} mã tăng, {t.declines} mã giảm."
            )
        second = (
            f"Có {t.new_highs} mã lập đỉnh 52 tuần và {t.new_lows} mã chạm đáy 52 tuần; "
            "chỉ gồm mã đang niêm yết nên kết quả có thể đẹp hơn thực tế."
        )
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        t = self.today

        def share(v: float | None) -> str:
            return fmt.pct(v, 0, signed=False) if v is not None else "chưa đủ dữ liệu"

        return [
            f"Trên MA50: {t.above_ma50}/{t.n_ma50} ({share(t.pct_above_ma50)}), percentile "
            f"{share(self.percentiles.get('pct_above_ma50'))}.",
            f"Trên MA200: {t.above_ma200}/{t.n_ma200} ({share(t.pct_above_ma200)}), percentile "
            f"{share(self.percentiles.get('pct_above_ma200'))}.",
            f"Tăng/giảm: {t.advances}/{t.declines}, percentile chênh lệch tăng − giảm "
            f"{share(self.percentiles.get('advance_decline'))}.",
            f"Đỉnh/đáy 52 tuần: {t.new_highs}/{t.new_lows}; {fmt.count(self.n_days)} phiên "
            f"{self.period.text()}, {len(self.tickers)} mã.",
        ]

    def warnings(self) -> list[str]:
        return [SURVIVORSHIP_WARNING, *small_sample_warning(self.n_days, "phiên lịch sử")]


def _ticker_flags(frame: PriceFrame) -> pd.DataFrame:
    close = frame.close
    ma50 = close.rolling(50, min_periods=50).mean()
    ma200 = close.rolling(200, min_periods=200).mean()
    hi = close.rolling(HIGH_LOW_WINDOW, min_periods=HIGH_LOW_WINDOW).max()
    lo = close.rolling(HIGH_LOW_WINDOW, min_periods=HIGH_LOW_WINDOW).min()
    prev = close.shift(1)
    return pd.DataFrame(
        {
            "traded": 1,
            "above_ma50": (close > ma50) & ma50.notna(),
            "n_ma50": ma50.notna(),
            "above_ma200": (close > ma200) & ma200.notna(),
            "n_ma200": ma200.notna(),
            "advances": (close > prev) & prev.notna(),
            "declines": (close < prev) & prev.notna(),
            "new_highs": (close >= hi) & hi.notna(),
            "new_lows": (close <= lo) & lo.notna(),
        },
        index=frame.data.index,
    ).astype(int)


def breadth_table(frames: Mapping[str, PriceFrame]) -> pd.DataFrame:
    """One row per date: counts summed over the tickers trading that day."""
    parts = [_ticker_flags(f) for f in frames.values() if len(f)]
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts).groupby(level=0).sum().sort_index()


def _day(day: pd.Timestamp, row: pd.Series) -> BreadthDay:
    return BreadthDay(
        day=day.date(),
        n_tickers=int(row["traded"]),
        **{k: int(row[k]) for k in row.index if k != "traded"},
    )


def analyze_breadth(
    frames: Mapping[str, PriceFrame], *, universe: str = "đang xét", as_of: date | None = None
) -> BreadthReport:
    """Breadth of ``frames`` on ``as_of`` (default: the last date) vs every earlier day."""
    cut = {t: truncate(f, as_of) for t, f in frames.items()}
    table = breadth_table(cut)
    if table.empty:
        raise ValueError("no price data in the basket")
    pct50 = (table["above_ma50"] / table["n_ma50"]).where(table["n_ma50"] > 0)
    pct200 = (table["above_ma200"] / table["n_ma200"]).where(table["n_ma200"] > 0)
    ad = (table["advances"] - table["declines"]).astype(float)
    series = {"pct_above_ma50": pct50, "pct_above_ma200": pct200, "advance_decline": ad}
    percentiles = {
        k: (percentile_rank(s.to_numpy(), float(s.iloc[-1])) if np.isfinite(s.iloc[-1]) else None)
        for k, s in series.items()
    }
    period = Period.of(table.index)
    assert period is not None
    return BreadthReport(
        universe=universe,
        tickers=sorted(t for t, f in cut.items() if len(f)),
        period=period,
        n_days=len(table),
        today=_day(table.index[-1], table.iloc[-1]),
        percentiles=percentiles,
    )
