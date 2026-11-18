"""Liquidity of one ticker: traded value, sessions to exit a position, limit-up/down sessions.

- Traded value of a session = close * volume (VND, adjusted close: an approximation of the
  matched value, which the data does not carry). ADTV = mean over the last 20 / 60 sessions;
  ``None`` until that many sessions exist.
- Sessions to exit = ceil(position value / (participation * ADTV)) using the lower of ADTV20
  and ADTV60 (the conservative one).
- Ceiling / floor sessions: close-to-close change >= limit - tolerance (ceiling) or
  <= -(limit - tolerance) (floor) in the last 250 sessions. Limits: HOSE 7%, HNX 10%,
  UPCoM 15%. The tolerance (default 0.5 percentage point) absorbs tick rounding of the
  ceiling price; on adjusted closes, and for UPCoM whose reference is the previous session's
  average price, the count is an approximation.
- Foreign room has no data source yet: pass it when known, otherwise it is ``Unavailable``.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Final, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from src.stats import _format as fmt
from src.stats.common import Period, Unavailable, money, summary, truncate
from src.stats.frame import PriceFrame

Exchange = Literal["HOSE", "HNX", "UPCOM"]
PRICE_LIMITS: Final[dict[str, float]] = {"HOSE": 0.07, "HNX": 0.10, "UPCOM": 0.15}
DEFAULT_PARTICIPATION = 0.20
DEFAULT_TOLERANCE = 0.005
LIMIT_LOOKBACK = 250
NO_FOREIGN_ROOM = Unavailable(reason="Chưa có nguồn dữ liệu room ngoại.")


class ForeignRoom(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: Literal[True] = True
    remaining_share: float = Field(ge=0.0, le=1.0)


class ExitEstimate(BaseModel):
    model_config = ConfigDict(frozen=True)

    position_value: float
    participation: float
    adtv_used: float
    sessions: int


class LiquidityReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    exchange: Exchange
    period: Period
    adtv20: float | None
    adtv60: float | None
    exit: ExitEstimate | Unavailable
    limit: float
    limit_sessions: int
    ceiling_sessions: int
    floor_sessions: int
    foreign_room: ForeignRoom | Unavailable

    def plain_summary(self) -> str:
        if self.adtv20 is None:
            first = (
                f"Chưa đủ 20 phiên để tính giá trị giao dịch trung bình của {self.ticker} "
                f"({self.period.text()})."
            )
        else:
            first = (
                f"Giá trị giao dịch trung bình 20 phiên của {self.ticker} là {money(self.adtv20)}"
            )
            if isinstance(self.exit, ExitEstimate):
                first += (
                    f"; nếu mỗi phiên chỉ bán tối đa {fmt.pct(self.exit.participation, 0, signed=False)} "
                    f"mức đó thì cần khoảng {self.exit.sessions} phiên để bán hết "
                    f"{money(self.exit.position_value)}"
                )
            first += "."
        limit = fmt.pct(self.limit, 0, signed=False)
        second = (
            f"Trong {self.limit_sessions} phiên gần nhất đến {fmt.day(self.period.end)} có "
            f"{self.ceiling_sessions} phiên tăng trần và {self.floor_sessions} phiên giảm sàn "
            f"(biên ±{limit} của {self.exchange})."
        )
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        def adtv(v: float | None) -> str:
            return money(v) if v is not None else "chưa đủ dữ liệu"

        lines = [f"ADTV 20 phiên: {adtv(self.adtv20)}; ADTV 60 phiên: {adtv(self.adtv60)}."]
        if isinstance(self.exit, ExitEstimate):
            lines.append(
                f"Thoát vị thế {money(self.exit.position_value)} ở mức "
                f"{fmt.pct(self.exit.participation, 0, signed=False)} ADTV "
                f"({money(self.exit.adtv_used)}): {self.exit.sessions} phiên."
            )
        else:
            lines.append(f"Số phiên để thoát vị thế: {self.exit.reason}")
        lines.append(
            f"Phiên trần/sàn trong {self.limit_sessions} phiên: {self.ceiling_sessions} trần, "
            f"{self.floor_sessions} sàn (xấp xỉ từ giá Close đã điều chỉnh)."
        )
        if isinstance(self.foreign_room, ForeignRoom):
            lines.append(
                f"Room ngoại còn lại: {fmt.pct(self.foreign_room.remaining_share, signed=False)}."
            )
        else:
            lines.append(f"Room ngoại: {self.foreign_room.reason}")
        return lines

    def warnings(self) -> list[str]:
        out = []
        if self.limit_sessions < LIMIT_LOOKBACK:
            out.append(f"Chỉ có {self.limit_sessions} phiên dữ liệu, ít hơn {LIMIT_LOOKBACK}.")
        return out


def traded_value(frame: PriceFrame) -> np.ndarray:
    return (frame.close * frame.volume).to_numpy(dtype=float)


def adtv(frame: PriceFrame, sessions: int) -> float | None:
    """Mean traded value of the last ``sessions`` sessions (None if fewer exist)."""
    values = traded_value(frame)
    if len(values) < sessions:
        return None
    return float(values[-sessions:].mean())


def sessions_to_exit(position_value: float, adtv_value: float, participation: float) -> int:
    if position_value <= 0:
        return 0
    if adtv_value <= 0:
        raise ValueError("ADTV must be > 0")
    return math.ceil(position_value / (participation * adtv_value))


def limit_counts(
    frame: PriceFrame,
    limit: float,
    *,
    lookback: int = LIMIT_LOOKBACK,
    tolerance: float = DEFAULT_TOLERANCE,
) -> tuple[int, int, int]:
    """(sessions examined, ceiling sessions, floor sessions) over the last ``lookback`` changes."""
    change = frame.close.pct_change().to_numpy(dtype=float)[1:][-lookback:]
    edge = limit - tolerance
    return (
        len(change),
        int(np.count_nonzero(change >= edge)),
        int(np.count_nonzero(change <= -edge)),
    )


def analyze_liquidity(
    frame: PriceFrame,
    exchange: Exchange,
    *,
    as_of: date | None = None,
    position_value: float | None = None,
    participation: float = DEFAULT_PARTICIPATION,
    foreign_room: float | None = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> LiquidityReport:
    """Liquidity using only sessions dated <= ``as_of``."""
    if not 0 < participation <= 1:
        raise ValueError("participation must be in (0, 1]")
    f = truncate(frame, as_of)
    period = Period.of(f.data.index)
    if period is None:
        raise ValueError(f"no price data for {frame.ticker}")
    a20, a60 = adtv(f, 20), adtv(f, 60)
    exit_: ExitEstimate | Unavailable
    known = [a for a in (a20, a60) if a is not None]
    if position_value is None:
        exit_ = Unavailable(reason="Chưa nhập giá trị vị thế.")
    elif not known or min(known) <= 0:
        exit_ = Unavailable(reason="Chưa đủ 20 phiên có giao dịch để tính ADTV.")
    else:
        used = min(known)
        exit_ = ExitEstimate(
            position_value=position_value,
            participation=participation,
            adtv_used=used,
            sessions=sessions_to_exit(position_value, used, participation),
        )
    limit = PRICE_LIMITS[exchange]
    n, ceil_n, floor_n = limit_counts(f, limit, tolerance=tolerance)
    return LiquidityReport(
        ticker=f.ticker,
        exchange=exchange,
        period=period,
        adtv20=a20,
        adtv60=a60,
        exit=exit_,
        limit=limit,
        limit_sessions=n,
        ceiling_sessions=ceil_n,
        floor_sessions=floor_n,
        foreign_room=(
            NO_FOREIGN_ROOM if foreign_room is None else ForeignRoom(remaining_share=foreign_room)
        ),
    )
