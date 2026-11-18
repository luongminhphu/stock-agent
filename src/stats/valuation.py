"""Valuation percentile (P/E, P/B) of a ticker vs its own history and vs sector peers.

Point in time: on ``as_of`` only snapshots published on or before ``as_of`` are visible
(``PitFundamentals``). Own history = values published in the ``years`` before ``as_of``
(default 10). Peers are compared on the same date with the value each peer had published by
then. Non-positive ratios (losses, negative equity) are excluded: a negative P/E has no
"cheap/expensive" ordering. Publication dates of quarterly results are estimated (quarter end
+ 45 days) upstream; the report says so when ``estimated_publication`` is set.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import (
    Period,
    Quantiles,
    Unavailable,
    number,
    percentile_rank,
    small_sample_note,
    summary,
)
from src.stats.pit import PitFundamentals
from src.stats.report import SMALL_SAMPLE

Metric = Literal["pe", "pb"]
FIELD_LABELS: dict[str, str] = {"pe": "P/E", "pb": "P/B"}
DEFAULT_YEARS = 10
ESTIMATED_PUBLICATION_NOTE = "Ngày công bố KQKD là ước tính (cuối quý + 45 ngày)."


class OwnHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: Literal[True] = True
    period: Period
    percentile: float
    n_lower_or_equal: int
    quantiles: Quantiles


class PeerComparison(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: Literal[True] = True
    n_peers: int
    percentile: float
    n_lower_or_equal: int
    median: float
    missing_peers: list[str]


class FieldValuation(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: Literal[True] = True
    field: Metric
    current: float
    published_on: date
    own: OwnHistory | Unavailable
    peers: PeerComparison | Unavailable

    @property
    def label(self) -> str:
        return FIELD_LABELS[self.field]


class ValuationReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    as_of: date
    years: int
    fields: dict[str, FieldValuation | Unavailable]
    estimated_publication: bool

    def plain_summary(self) -> str:
        pe = self.fields.get("pe")
        if not isinstance(pe, FieldValuation):
            reason = pe.reason if isinstance(pe, Unavailable) else "Chưa có dữ liệu."
            return summary(
                f"Chưa có P/E của {self.ticker} tại ngày {fmt.day(self.as_of)}: {reason}"
            )
        if isinstance(pe.own, OwnHistory):
            own = pe.own
            first = (
                f"Ngày {fmt.day(self.as_of)}, P/E của {self.ticker} là {number(pe.current, 1)}, "
                f"cao hơn hoặc bằng {own.n_lower_or_equal}/{own.quantiles.n} lần công bố "
                f"{own.period.text()} ({fmt.pct(own.percentile, 0, signed=False)})"
            )
            note = small_sample_note(own.quantiles.n, "lần công bố")
            first += f"; {note}." if note else "."
        else:
            first = (
                f"Ngày {fmt.day(self.as_of)}, P/E của {self.ticker} là {number(pe.current, 1)}; "
                f"{_lower_first(pe.own.reason)}"
            )
        if isinstance(pe.peers, PeerComparison):
            peers = pe.peers
            second = (
                f"So với {peers.n_peers} mã cùng ngành cùng ngày, P/E này cao hơn hoặc bằng "
                f"{peers.n_lower_or_equal}/{peers.n_peers} mã (trung vị ngành {number(peers.median, 1)})."
            )
        else:
            second = f"So sánh cùng ngành: {pe.peers.reason}"
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines: list[str] = []
        for name, fv in self.fields.items():
            label = FIELD_LABELS[name]
            if isinstance(fv, Unavailable):
                lines.append(f"{label}: {fv.reason}")
                continue
            lines.append(
                f"{label} hiện tại {number(fv.current, 2)} (công bố {fmt.day(fv.published_on)})."
            )
            if isinstance(fv.own, OwnHistory):
                lines.append(
                    f"{label} {self.years} năm (n = {fv.own.quantiles.n}, {fv.own.period.text()}): "
                    f"{fv.own.quantiles.text('number')}; percentile "
                    f"{fmt.pct(fv.own.percentile, 0, signed=False)}."
                )
            else:
                lines.append(f"{label} lịch sử: {fv.own.reason}")
            if isinstance(fv.peers, PeerComparison):
                lines.append(
                    f"{label} cùng ngành ({fv.peers.n_peers} mã): percentile "
                    f"{fmt.pct(fv.peers.percentile, 0, signed=False)}, trung vị {number(fv.peers.median, 2)}."
                )
            else:
                lines.append(f"{label} cùng ngành: {fv.peers.reason}")
        return lines

    def warnings(self) -> list[str]:
        out = [ESTIMATED_PUBLICATION_NOTE] if self.estimated_publication else []
        for name, fv in self.fields.items():
            own = fv.own if isinstance(fv, FieldValuation) else None
            if isinstance(own, OwnHistory) and own.quantiles.n < SMALL_SAMPLE:
                out.append(
                    f"{FIELD_LABELS[name]}: chỉ có {own.quantiles.n} lần công bố, dưới "
                    f"{SMALL_SAMPLE} nên kết quả kém tin cậy."
                )
        return out


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _positive(v: float | None) -> bool:
    return v is not None and bool(np.isfinite(v)) and v > 0


def own_history(
    pit: PitFundamentals, field: Metric, as_of: date, current: float, years: int
) -> OwnHistory | Unavailable:
    start = as_of - timedelta(days=round(365.25 * years))
    snaps = [
        s
        for s in pit.snapshots
        if start < s.published_on <= as_of and _positive(s.values.get(field))
    ]
    if len(snaps) < 2:
        return Unavailable(reason=f"Chưa đủ lịch sử {FIELD_LABELS[field]} để so sánh.")
    values = np.array([s.values[field] for s in snaps], dtype=float)
    return OwnHistory(
        period=Period(start=snaps[0].published_on, end=snaps[-1].published_on),
        percentile=percentile_rank(values, current) or 0.0,
        n_lower_or_equal=int(np.count_nonzero(values <= current)),
        quantiles=Quantiles.of(values),
    )


def peer_comparison(
    peers: Mapping[str, PitFundamentals] | None,
    ticker: str,
    field: Metric,
    as_of: date,
    current: float,
) -> PeerComparison | Unavailable:
    if not peers:
        return Unavailable(reason="Chưa có danh sách mã cùng ngành.")
    values: list[float] = []
    missing: list[str] = []
    for name, pit in sorted(peers.items()):
        if name == ticker:
            continue
        v = pit.value_as_of(field, as_of)
        if _positive(v):
            values.append(float(v))  # type: ignore[arg-type]
        else:
            missing.append(name)
    if not values:
        return Unavailable(reason=f"Chưa có {FIELD_LABELS[field]} của mã cùng ngành tại ngày này.")
    arr = np.asarray(values)
    return PeerComparison(
        n_peers=len(values),
        percentile=percentile_rank(arr, current) or 0.0,
        n_lower_or_equal=int(np.count_nonzero(arr <= current)),
        median=float(np.median(arr)),
        missing_peers=missing,
    )


def field_valuation(
    ticker: str,
    pit: PitFundamentals,
    field: Metric,
    as_of: date,
    *,
    peers: Mapping[str, PitFundamentals] | None = None,
    years: int = DEFAULT_YEARS,
) -> FieldValuation | Unavailable:
    snap = pit.as_of(as_of)
    current = None if snap is None else snap.values.get(field)
    if snap is None or not _positive(current):
        return Unavailable(reason=f"Chưa có {FIELD_LABELS[field]} dương đã công bố tại ngày này.")
    assert current is not None
    return FieldValuation(
        field=field,
        current=current,
        published_on=snap.published_on,
        own=own_history(pit, field, as_of, current, years),
        peers=peer_comparison(peers, ticker, field, as_of, current),
    )


def analyze_valuation(
    ticker: str,
    pit: PitFundamentals | None,
    as_of: date,
    *,
    peers: Mapping[str, PitFundamentals] | None = None,
    years: int = DEFAULT_YEARS,
    fields: tuple[Metric, ...] = ("pe", "pb"),
    estimated_publication: bool = True,
) -> ValuationReport:
    """P/E and P/B percentiles on ``as_of`` (only data published on or before that day)."""
    out: dict[str, FieldValuation | Unavailable] = {}
    for f in fields:
        if pit is None:
            out[f] = Unavailable(reason="Chưa có dữ liệu cơ bản của mã này.")
        else:
            out[f] = field_valuation(ticker, pit, f, as_of, peers=peers, years=years)
    return ValuationReport(
        ticker=ticker,
        as_of=as_of,
        years=years,
        fields=out,
        estimated_publication=estimated_publication,
    )
