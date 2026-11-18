"""Briefing DTOs.

Owner: api segment.
Expose BriefOutput to API clients without leaking AI layer internals.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from src.api.dto.common import V1RequestModel


class BriefResponse(BaseModel):
    snapshot_id: int | None = None
    phase: str | None = None  # persisted phase ("morning" | "eod")
    created_at: datetime | None = None  # snapshot generation time — used by dashboard clock
    headline: str
    # [LEGACY] market lean of pre-2F snapshots; new briefs carry no lean (default UNCERTAIN).
    sentiment: str | None = None
    summary: str
    # PR 2F: deterministic lines, metrics at <= P5 / >= P95 of their own history.
    extremes: list[str] = []
    summary_source: Literal["ai", "rules"] | None = None
    key_movers: list[str]
    watchlist_alerts: list[str]
    action_items: list[str]


class FeedbackRequest(V1RequestModel):
    outcome: Literal["acted", "watching", "skipped"]
