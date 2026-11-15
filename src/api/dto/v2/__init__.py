"""API v2 DTO conventions (Giai đoạn 2).

Owner: api segment. Every /api/v2 response uses these shapes:

* ``Envelope[T]``: ``{"data": T, "meta": Meta}``. ``meta.partial`` lists panels
  that failed so a screen can still render the rest.
* Errors: ``{"error": ErrorBody}`` (see ``src.api.errors``), never ``str(exc)``.
* Lists that grow (journal, trades, reviews) use cursor pagination via
  ``CursorPage[T]``; no offset pagination. ``limit`` max 100.
* Money/prices stay JSON numbers with today's values (Decimal is deferred, Q4);
  ratios are fractions (0.64), formatting happens in the frontend.
* Request models inherit ``RequestModel`` (``extra="forbid"``) to block mass
  assignment.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

MAX_PAGE_LIMIT = 100


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Meta(BaseModel):
    as_of: date | None = None  # trading session the numbers refer to
    generated_at: datetime
    stale: bool = False
    partial: list[str] = Field(default_factory=list)


class Envelope[T](BaseModel):
    data: T
    meta: Meta


class ErrorBody(BaseModel):
    code: str
    message: str
    trace_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class CursorPage[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class PageQuery(RequestModel):
    cursor: str | None = None
    limit: int = Field(default=50, ge=1, le=MAX_PAGE_LIMIT)


TICKER_PATTERN = r"^[A-Z0-9]{1,10}$"
