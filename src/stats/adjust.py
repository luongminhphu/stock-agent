"""Corporate-action price adjustment (backward) and a cross-check of a vendor-adjusted series.

Convention: prices on and after the newest ex-date stay as traded; every earlier bar is
multiplied by the product of the factors of all later ex-dates ("backward adjustment").

Factor of one ex-date, with ``P`` the raw close of the last session before the ex-date and all
events sharing that ex-date combined (HOSE/HNX reference-price rule):

    P_ex = ((P - D) + r * S) / (1 + b + r) / s
    f    = P_ex / P

where ``D`` is the total cash dividend per share, ``b`` the stock-dividend + bonus ratio (new
shares per share held), ``r`` the rights ratio with subscription price ``S`` and ``s`` the split
ratio (shares after per share before, 2.0 for a 1:2 split). Volumes before the ex-date are
multiplied by the share multiplier ``(1 + b + r) * s`` so volume ratios stay comparable.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from itertools import groupby
from typing import Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.stats import _format as fmt
from src.stats.frame import PRICE_COLUMNS, PriceFrame


class CorporateActionKind(StrEnum):
    CASH_DIVIDEND = "cash_dividend"
    STOCK_DIVIDEND = "stock_dividend"
    BONUS_SHARES = "bonus_shares"
    SPLIT = "split"
    RIGHTS_ISSUE = "rights_issue"


_KIND_VI: dict[CorporateActionKind, str] = {
    CorporateActionKind.CASH_DIVIDEND: "cổ tức tiền",
    CorporateActionKind.STOCK_DIVIDEND: "cổ tức cổ phiếu",
    CorporateActionKind.BONUS_SHARES: "cổ phiếu thưởng",
    CorporateActionKind.SPLIT: "chia tách",
    CorporateActionKind.RIGHTS_ISSUE: "phát hành quyền mua",
}


class CorporateAction(BaseModel):
    """One corporate action of a ticker on its ex-date (ngày GDKHQ).

    - ``cash_dividend``: ``cash_per_share`` in VND.
    - ``stock_dividend`` / ``bonus_shares``: ``ratio`` = new shares per share held (20% = 0.2).
    - ``split``: ``ratio`` = shares after per share before (1:2 split = 2.0).
    - ``rights_issue``: ``ratio`` = new shares per share held, ``subscription_price`` in VND
      (may be unknown; the action is then skipped with a data warning).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ex_date: date
    kind: CorporateActionKind
    ratio: float | None = Field(default=None, gt=0)
    cash_per_share: float | None = Field(default=None, gt=0)
    subscription_price: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if self.kind is CorporateActionKind.CASH_DIVIDEND:
            if self.cash_per_share is None:
                raise ValueError("cash_dividend needs cash_per_share")
        elif self.ratio is None:
            raise ValueError(f"{self.kind.value} needs ratio")
        return self

    @property
    def label_vi(self) -> str:
        return _KIND_VI[self.kind]


class DataWarning(BaseModel):
    """A data-quality warning attached to results; ``message`` is plain Vietnamese."""

    model_config = ConfigDict(frozen=True)

    code: Literal[
        "unadjusted_jump",
        "double_adjusted_jump",
        "ex_date_not_in_data",
        "rights_price_unknown",
    ]
    ex_date: date
    message: str
    expected_jump: float | None = None
    observed_jump: float | None = None


@dataclass(frozen=True)
class AdjustmentResult:
    frame: PriceFrame
    factors: pd.Series  # cumulative price factor per bar (1.0 on/after the last ex-date)
    warnings: list[DataWarning] = field(default_factory=list)


def _group_by_ex_date(
    actions: Iterable[CorporateAction],
) -> list[tuple[date, list[CorporateAction]]]:
    ordered = sorted(actions, key=lambda a: a.ex_date)
    return [(d, list(g)) for d, g in groupby(ordered, key=lambda a: a.ex_date)]


def ex_date_factor(
    cum_price: float, actions: Sequence[CorporateAction]
) -> tuple[float, float, list[CorporateAction]]:
    """Return ``(price_factor, share_multiplier, skipped)`` for actions sharing one ex-date.

    Rights issues without a subscription price are skipped (returned in ``skipped``).
    """
    if cum_price <= 0:
        raise ValueError("cum_price must be > 0")
    cash = bonus = rights = rights_cash = 0.0
    split = 1.0
    skipped: list[CorporateAction] = []
    for a in actions:
        if a.kind is CorporateActionKind.CASH_DIVIDEND:
            cash += a.cash_per_share or 0.0
        elif a.kind in (CorporateActionKind.STOCK_DIVIDEND, CorporateActionKind.BONUS_SHARES):
            bonus += a.ratio or 0.0
        elif a.kind is CorporateActionKind.SPLIT:
            split *= a.ratio or 1.0
        elif a.subscription_price is None:
            skipped.append(a)
        else:
            rights += a.ratio or 0.0
            rights_cash += (a.ratio or 0.0) * a.subscription_price
    shares = (1.0 + bonus + rights) * split
    ex_price = (cum_price - cash + rights_cash) / shares
    if ex_price <= 0:
        raise ValueError("corporate actions imply a non-positive ex-date price")
    return ex_price / cum_price, shares, skipped


def _prev_close(frame: PriceFrame, ex_date: date) -> float | None:
    before = frame.close.loc[: pd.Timestamp(ex_date) - pd.Timedelta(days=1)]
    return float(before.iloc[-1]) if len(before) else None


def adjust_prices(raw: PriceFrame, actions: Iterable[CorporateAction]) -> AdjustmentResult:
    """Backward-adjust a raw (as-traded) frame for ``actions``."""
    if raw.adjusted:
        raise ValueError("adjust_prices expects an unadjusted frame (adjusted=False)")
    price_factor = pd.Series(1.0, index=raw.data.index)
    volume_factor = pd.Series(1.0, index=raw.data.index)
    warnings: list[DataWarning] = []
    for ex_date, group in _group_by_ex_date(actions):
        cum = _prev_close(raw, ex_date)
        if cum is None:
            continue  # ex-date before the first bar: nothing to adjust
        f, shares, skipped = ex_date_factor(cum, group)
        warnings.extend(_rights_unknown(ex_date) for _ in skipped)
        before = raw.data.index < pd.Timestamp(ex_date)
        price_factor[before] *= f
        volume_factor[before] *= shares
    data = raw.data.copy()
    for col in PRICE_COLUMNS:
        data[col] = data[col] * price_factor
    data["volume"] = data["volume"] * volume_factor
    return AdjustmentResult(raw.with_data(data, adjusted=True), price_factor, warnings)


def _rights_unknown(ex_date: date) -> DataWarning:
    return DataWarning(
        code="rights_price_unknown",
        ex_date=ex_date,
        message=(
            f"Chưa có giá phát hành quyền mua ngày GDKHQ {fmt.day(ex_date)}, "
            "chưa kiểm được hệ số điều chỉnh."
        ),
    )


def cross_check(
    adjusted: PriceFrame,
    actions: Iterable[CorporateAction],
    *,
    min_jump: float = 0.02,
) -> list[DataWarning]:
    """Compare price jumps around each ex-date of a vendor-adjusted series with the events.

    For an ex-date the observed jump is ``open(ex) / close(previous session) - 1``. A correctly
    adjusted series shows only a market move (near 0); an unadjusted one shows the mechanical
    drop ``f - 1``; a double-adjusted one shows ``1/f - 1``. The nearest candidate wins.
    Factors use the series' own previous close as ``P`` (exact for share events, a close
    approximation for cash dividends). Events whose expected jump is below ``min_jump`` cannot
    be told apart from market noise and are not checked; neither are ex-dates with a rights
    issue of unknown subscription price (only ``rights_price_unknown`` is reported). Ex-dates
    outside the data are ignored. A large genuine market move on an ex-date (e.g. a ceiling
    session) can still be reported, so warnings mean "check this", not "wrong".
    """
    data = adjusted.data
    if data.empty:
        return []
    first, last = data.index[0], data.index[-1]
    out: list[DataWarning] = []
    for ex_date, group in _group_by_ex_date(actions):
        ts = pd.Timestamp(ex_date)
        if ts <= first or ts > last:
            continue
        prev = _prev_close(adjusted, ex_date)
        if prev is None or ts not in data.index:
            out.append(_not_in_data(ex_date))
            continue
        f, _, skipped = ex_date_factor(prev, group)
        if skipped:
            # The expected jump is unknown while a rights price is missing: report that only.
            out.extend(_rights_unknown(ex_date) for _ in skipped)
            continue
        warning = _classify_jump(ex_date, data.loc[ts], prev, f, min_jump)
        if warning is not None:
            out.append(warning)
    return out


def _classify_jump(
    ex_date: date, bar: pd.Series, prev_close: float, f: float, min_jump: float
) -> DataWarning | None:
    expected = f - 1.0
    if abs(expected) < min_jump:
        return None
    open_ = float(bar["open"])
    ref = open_ if open_ > 0 else float(bar["close"])
    observed = ref / prev_close - 1.0
    candidates = {"ok": 0.0, "unadjusted_jump": expected, "double_adjusted_jump": 1.0 / f - 1.0}
    verdict = min(candidates, key=lambda k: abs(observed - candidates[k]))
    if verdict == "ok":
        return None
    what = "chưa được điều chỉnh" if verdict == "unadjusted_jump" else "bị điều chỉnh hai lần"
    return DataWarning(
        code=verdict,  # type: ignore[arg-type]
        ex_date=ex_date,
        message=(
            f"Giá quanh ngày GDKHQ {fmt.day(ex_date)} có vẻ {what} "
            f"(bước nhảy {fmt.pct(observed)}, sự kiện tương ứng {fmt.pct(expected)})."
        ),
        expected_jump=expected,
        observed_jump=observed,
    )


def _not_in_data(ex_date: date) -> DataWarning:
    return DataWarning(
        code="ex_date_not_in_data",
        ex_date=ex_date,
        message=f"Ngày GDKHQ {fmt.day(ex_date)} không có phiên giao dịch trong dữ liệu giá.",
    )
