"""Decision-log metrics over closed trades, and the same cash flows put into a benchmark.

- P&L of a trade = (exit - entry) * qty for a long, (entry - exit) * qty for a short, minus fees.
  Return = P&L / (entry * qty). A win is P&L > 0.
- Expectancy = mean P&L per trade (VND) and mean return per trade.
- Holding time is in calendar days (exit_date - entry_date); the trade log has no session
  calendar. Losers held longer than winners on average is the disposition-effect pattern.
- Benchmark with the same cash flows: on each entry date the trade's cost (entry * qty) buys the
  benchmark at its close as of that date (last session on or before it); on the exit date that
  holding is sold at the benchmark close as of the exit date. Trades outside the benchmark's
  history are left out of the comparison (counted). Shorts use the same long benchmark
  purchase: the question is "what if this cash had been put in the index instead".
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.stats import _format as fmt
from src.stats.common import (
    Period,
    Unavailable,
    money,
    small_sample_note,
    small_sample_warning,
    summary,
)
from src.stats.frame import PriceFrame


class ClosedTrade(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    side: Literal["long", "short"] = "long"
    entry_date: date
    exit_date: date
    entry_price: float = Field(gt=0)
    exit_price: float = Field(gt=0)
    qty: float = Field(gt=0)
    fees: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> ClosedTrade:
        if self.exit_date < self.entry_date:
            raise ValueError("exit_date must be on or after entry_date")
        return self

    @property
    def cost(self) -> float:
        return self.entry_price * self.qty

    @property
    def pnl(self) -> float:
        sign = 1.0 if self.side == "long" else -1.0
        return sign * (self.exit_price - self.entry_price) * self.qty - self.fees

    @property
    def ret(self) -> float:
        return self.pnl / self.cost

    @property
    def holding_days(self) -> int:
        return (self.exit_date - self.entry_date).days


class BenchmarkComparison(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: Literal[True] = True
    benchmark: str
    n_trades: int
    n_excluded: int
    invested: float
    trades_pnl: float
    benchmark_pnl: float

    @property
    def trades_return(self) -> float:
        return self.trades_pnl / self.invested

    @property
    def benchmark_return(self) -> float:
        return self.benchmark_pnl / self.invested


class DecisionReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    period: Period
    n_trades: int
    wins: int
    win_rate: float
    expectancy: float
    expectancy_return: float
    avg_win: float | None
    avg_loss: float | None
    avg_hold_winners: float | None
    avg_hold_losers: float | None
    disposition_effect: bool
    benchmark: BenchmarkComparison | Unavailable

    def plain_summary(self) -> str:
        first = (
            f"{self.period.text().capitalize()}, {self.wins}/{self.n_trades} lệnh đã đóng có lãi "
            f"({fmt.pct(self.win_rate, 0, signed=False)}), bình quân mỗi lệnh "
            f"{fmt.pct(self.expectancy_return)} ({money(self.expectancy)})"
        )
        note = small_sample_note(self.n_trades, "lệnh")
        first += f"; {note}." if note else "."
        parts: list[str] = []
        if self.avg_hold_losers is not None and self.avg_hold_winners is not None:
            parts.append(
                f"Lệnh lỗ được giữ trung bình {number_days(self.avg_hold_losers)}, lệnh lãi "
                f"{number_days(self.avg_hold_winners)}"
            )
        if isinstance(self.benchmark, BenchmarkComparison):
            b = self.benchmark
            parts.append(
                f"cùng dòng tiền đặt vào {b.benchmark} cho {fmt.pct(b.benchmark_return)} so với "
                f"{fmt.pct(b.trades_return)} của {b.n_trades} lệnh"
            )
        second = "; ".join(parts)
        if second:
            second = second[:1].upper() + second[1:] + "."
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = [
            f"Win rate: {self.wins}/{self.n_trades} lệnh ({fmt.pct(self.win_rate, 0, signed=False)}).",
            f"Expectancy: {money(self.expectancy)} mỗi lệnh ({fmt.pct(self.expectancy_return)}).",
        ]
        if self.avg_win is not None or self.avg_loss is not None:
            win = money(self.avg_win) if self.avg_win is not None else "—"
            loss = money(self.avg_loss) if self.avg_loss is not None else "—"
            lines.append(f"Lãi trung bình lệnh lãi: {win}; lỗ trung bình lệnh lỗ: {loss}.")
        if self.avg_hold_winners is not None and self.avg_hold_losers is not None:
            verdict = (
                "lệnh lỗ được giữ lâu hơn"
                if self.disposition_effect
                else "lệnh lỗ không giữ lâu hơn"
            )
            lines.append(
                f"Thời gian giữ: lãi {number_days(self.avg_hold_winners)}, lỗ "
                f"{number_days(self.avg_hold_losers)} ({verdict})."
            )
        if isinstance(self.benchmark, BenchmarkComparison):
            b = self.benchmark
            lines.append(
                f"So với {b.benchmark} cùng dòng tiền ({b.n_trades} lệnh, bỏ {b.n_excluded}): "
                f"{money(b.benchmark_pnl)} so với {money(b.trades_pnl)} trên {money(b.invested)} đã giải ngân."
            )
        else:
            lines.append(f"So với chỉ số: {self.benchmark.reason}")
        return lines

    def warnings(self) -> list[str]:
        return small_sample_warning(self.n_trades, "lệnh")


def number_days(days: float) -> str:
    return f"{round(days)} ngày"


def _mean(values: Sequence[float]) -> float | None:
    return float(np.mean(values)) if values else None


def _asof(frame: PriceFrame, d: date) -> float | None:
    if frame.start is None or d < frame.start:
        return None
    return float(frame.close.loc[: pd.Timestamp(d)].iloc[-1])


def benchmark_same_cash_flows(
    trades: Sequence[ClosedTrade], benchmark: PriceFrame, name: str
) -> BenchmarkComparison | Unavailable:
    used: list[tuple[ClosedTrade, float]] = []
    for t in trades:
        b0, b1 = _asof(benchmark, t.entry_date), _asof(benchmark, t.exit_date)
        if b0 is None or b1 is None or (benchmark.end is not None and t.exit_date > benchmark.end):
            continue
        used.append((t, t.cost * (b1 / b0 - 1.0)))
    if not used:
        return Unavailable(reason=f"Chưa có giá {name} trong giai đoạn của các lệnh.")
    return BenchmarkComparison(
        benchmark=name,
        n_trades=len(used),
        n_excluded=len(trades) - len(used),
        invested=float(sum(t.cost for t, _ in used)),
        trades_pnl=float(sum(t.pnl for t, _ in used)),
        benchmark_pnl=float(sum(b for _, b in used)),
    )


def analyze_decisions(
    trades: Sequence[ClosedTrade],
    *,
    benchmark: PriceFrame | None = None,
    benchmark_name: str = "VN-Index",
) -> DecisionReport:
    if not trades:
        raise ValueError("no closed trades")
    wins = [t for t in trades if t.pnl > 0]
    losses = [t for t in trades if t.pnl <= 0]
    hold_w = _mean([t.holding_days for t in wins])
    hold_l = _mean([t.holding_days for t in losses])
    bench: BenchmarkComparison | Unavailable = (
        Unavailable(reason="Chưa có chuỗi giá chỉ số để so sánh.")
        if benchmark is None
        else benchmark_same_cash_flows(trades, benchmark, benchmark_name)
    )
    return DecisionReport(
        period=Period(
            start=min(t.entry_date for t in trades), end=max(t.exit_date for t in trades)
        ),
        n_trades=len(trades),
        wins=len(wins),
        win_rate=len(wins) / len(trades),
        expectancy=float(np.mean([t.pnl for t in trades])),
        expectancy_return=float(np.mean([t.ret for t in trades])),
        avg_win=_mean([t.pnl for t in wins]),
        avg_loss=_mean([t.pnl for t in losses]),
        avg_hold_winners=hold_w,
        avg_hold_losers=hold_l,
        disposition_effect=hold_w is not None and hold_l is not None and hold_l > hold_w,
        benchmark=bench,
    )
