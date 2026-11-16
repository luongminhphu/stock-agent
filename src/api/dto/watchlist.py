"""Watchlist DTOs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.api.dto.common import Ticker, V1RequestModel

NOTE_MAX = 500


class AddWatchlistItemRequest(V1RequestModel):
    ticker: Ticker
    note: str = Field(default="", max_length=NOTE_MAX)


class UpdateNoteRequest(V1RequestModel):
    """Body for PATCH /watchlist/{ticker}/note."""

    note: str = Field(
        ..., max_length=NOTE_MAX, description="New note text. Pass empty string to clear."
    )


class WatchlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticker: str
    note: str | None
    thesis_id: int | None
    added_at: datetime


class WatchlistListResponse(BaseModel):
    items: list[WatchlistItemResponse]
    total: int = 0

    def model_post_init(self, __context: object) -> None:
        self.total = len(self.items)
