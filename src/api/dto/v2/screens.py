"""v2 DTOs for screen endpoints (/api/v2/screens/*). Ratios are fractions (0.64)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceOut(_Out):
    episodes: int  # independent precedent episodes (120 sessions)
    wins: int | None  # episodes with a profit — the natural frequency "wins/episodes"
    win_prob: float | None  # shrunk toward the ticker's base rate
    base_win: float | None
    edge: float | None
    median: float | None
    p10: float | None
    p90: float | None
    typical_drawdown: float | None
    confidence: str  # cao | trung_binh | thap | khong_du
    suggestion: str  # NGHIENG_MUA | NGHIENG_TRANH | TRUNG_TINH | KHONG_DU_TIEN_LE


class PlanOut(_Out):
    id: int
    light: str | None  # xanh | vang | do | xam | None (not checked yet)
    summary: str | None
    checked_at: datetime | None
    stop_price: float | None
    target_price: float | None


class BoardRowOut(_Out):
    ticker: str
    held: bool
    watched: bool
    qty: float | None
    avg_cost: float | None
    price: float | None
    market_value: float | None
    weight: float | None  # share of portfolio value
    pnl: float | None  # vs average cost
    evidence: EvidenceOut
    drawdown_flag: str | None  # binh_thuong | sau_hon_tien_le
    state: dict[str, str]
    plan: PlanOut | None
    evidence_error: bool


class PlanLightCounts(_Out):
    xanh: int
    vang: int
    do: int
    none: int


class BoardSummaryOut(_Out):
    holdings: int
    watchlist_only: int
    portfolio_value: float
    weighted_win_prob: float | None
    holdings_wins: int | None
    holdings_episodes: int | None
    plan_lights: PlanLightCounts
    abnormal_drawdowns: list[str]
    insufficient: list[str]


class BoardScreenOut(_Out):
    summary: BoardSummaryOut
    rows: list[BoardRowOut]
