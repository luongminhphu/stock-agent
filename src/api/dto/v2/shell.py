"""v2 DTOs for the /app shell: market strip and ticker search."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StripItemOut(_Out):
    symbol: str
    label: str
    price: float
    change: float
    change_ratio: float  # 0.0048 = +0.48%
    at: datetime


class MarketStripOut(_Out):
    items: list[StripItemOut]
    as_of_time: datetime | None  # newest quote time; the strip shows it as "số liệu lúc HH:MM"


class SymbolHitOut(_Out):
    ticker: str
    name: str
    exchange: str
    known: bool


class SymbolSearchOut(_Out):
    query: str
    items: list[SymbolHitOut]
