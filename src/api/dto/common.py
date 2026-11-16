"""Shared request validation for the /api/v1 DTOs.

Owner: api segment.

* ``V1RequestModel``: base for v1 request bodies, ``extra="forbid"`` so unknown fields are a
  422 instead of being silently dropped (mass-assignment guard, SEC-10).
* ``Ticker`` / ``DerivCode``: body fields, normalised (strip + upper) and then checked against
  a strict pattern, so garbage never reaches a service or an error message (SEC-08/09).
* ``TickerPath`` / ``TickerQuery`` / ``DerivCodeQuery``: the same shapes for path and query
  parameters. FastAPI cannot normalise those before the pattern check, so they accept either
  case; handlers keep calling ``.upper()``.
"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import Path, Query
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

# VN stock tickers / indices: 3–10 uppercase letters or digits (FPT, VN30, VNINDEX).
TICKER_PATTERN = r"^[A-Z0-9]{3,10}$"
TICKER_PARAM_PATTERN = r"^[A-Za-z0-9]{3,10}$"
# VN30 index futures: VN30F2611 / VN30F1M (series) / KRX 41I1GB000.
DERIV_CODE_PATTERN = r"^(?:VN30F(?:\d{4}|[12][MQ])|41I1[0-9A-Z]{2}000)$"
DERIV_CODE_PARAM_PATTERN = r"^(?:[Vv][Nn]30[Ff](?:\d{4}|[12][MmQq])|41[Ii]1[0-9A-Za-z]{2}000)$"

_TICKER_RE = re.compile(TICKER_PATTERN)
_DERIV_RE = re.compile(DERIV_CODE_PATTERN)

FREE_TEXT_MAX = 2000  # notes / rationale upper bound when a field has no tighter limit
MAX_QTY = 1_000_000_000  # shares
MAX_STOCK_PRICE = 10_000_000  # VND per share
MAX_DERIV_PRICE = 100_000  # index points


class V1RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _normalize(v: object) -> object:
    return v.strip().upper() if isinstance(v, str) else v


def _check_ticker(v: str) -> str:
    if not _TICKER_RE.match(v):
        raise ValueError("Mã cổ phiếu không hợp lệ (3–10 chữ in hoa hoặc số, ví dụ FPT).")
    return v


def _check_deriv(v: str) -> str:
    if not _DERIV_RE.match(v):
        raise ValueError("Mã hợp đồng không hợp lệ (ví dụ VN30F1M, VN30F2612).")
    return v


Ticker = Annotated[
    str,
    BeforeValidator(_normalize),
    Field(max_length=10, json_schema_extra={"pattern": TICKER_PATTERN}),
    AfterValidator(_check_ticker),
]
DerivCode = Annotated[
    str,
    BeforeValidator(_normalize),
    Field(max_length=12, json_schema_extra={"pattern": DERIV_CODE_PATTERN}),
    AfterValidator(_check_deriv),
]

TickerPath = Annotated[str, Path(pattern=TICKER_PARAM_PATTERN, description="Mã cổ phiếu")]
TickerQuery = Annotated[str, Query(pattern=TICKER_PARAM_PATTERN, description="Mã cổ phiếu")]
OptionalTickerQuery = Annotated[
    str | None, Query(pattern=TICKER_PARAM_PATTERN, description="Lọc theo mã")
]
DerivCodeQuery = Annotated[str, Query(pattern=DERIV_CODE_PARAM_PATTERN, description="Mã HĐTL")]
