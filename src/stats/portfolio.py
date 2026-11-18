"""Portfolio-level statistics: correlation, sector concentration, bootstrap, crisis replay.

- Correlation: Pearson correlation of daily close-to-close returns on the dates every holding
  traded (inner join), over the last ``lookback`` common sessions.
- Concentration: weights are normalised to sum to 1; HHI = sum of squared sector shares
  (1/k for k equal sectors, 1 for one sector); tickers without a sector go to ``UNKNOWN_SECTOR``.
- Bootstrap: the historical daily portfolio return (constant weights, rebalanced daily) is
  resampled with a moving-block bootstrap (blocks of ``block`` consecutive sessions, random
  start, non-circular) to rebuild ``n_paths`` paths; each horizon reports P5/P50/P95 of the
  compounded return and how many paths ended below their start. Same ``seed`` -> same result.
- Crisis replay: buy-and-hold with the given weights over fixed VN-Index stress windows
  (``CRISIS_WINDOWS``); each holding uses its own history, or its proxy's (e.g. the index) when
  ``proxies`` names one. The portfolio drawdown is the largest peak-to-trough fall of the
  replayed value inside the window. Missing history -> ``Unavailable`` for that window.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Final

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.stats import _format as fmt
from src.stats.common import (
    Period,
    Unavailable,
    number,
    small_sample_note,
    small_sample_warning,
    summary,
    truncate,
)
from src.stats.frame import PriceFrame
from src.stats.report import SMALL_SAMPLE

UNKNOWN_SECTOR = "Chưa phân ngành"
DEFAULT_LOOKBACK = 250
DEFAULT_BOOT_HORIZONS: tuple[int, ...] = (20, 60, 250)
DEFAULT_BLOCK = 20
DEFAULT_PATHS = 5000
COVERAGE_SLACK = timedelta(days=10)


class CrisisWindow(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    start: date
    end: date


# VN-Index closing high right before each stress decline -> closing low of that decline.
# Checked against VCI daily VN-Index closes (gap-chart, history from 2004-01-05) on 18/11/2026:
#   2008: 03/10/2007 1106,60 -> 24/02/2009 235,50 (−78,7%); the all-time high of 12/03/2007
#         (1170,67) belongs to the 2007 domestic bubble, not to the global crisis.
#   2011: 09/02/2011 522,60 -> 06/01/2012 336,73 (−35,6%).
#   2018: 09/04/2018 1204,33 -> 11/07/2018 893,16 (−25,8%).
#   2020: 22/01/2020 991,46 (last session before Tết) -> 24/03/2020 659,21 (−33,5%).
#   2022: 04/04/2022 1524,70 -> 15/11/2022 911,90 (−40,2%); the January top (06/01/2022,
#         1528,57) is 0,25% higher but the bond-market stress starts in April.
CRISIS_WINDOWS: Final[tuple[CrisisWindow, ...]] = (
    CrisisWindow(
        key="2008",
        label="Khủng hoảng tài chính 2008",
        start=date(2007, 10, 3),
        end=date(2009, 2, 24),
    ),
    CrisisWindow(
        key="2011",
        label="Lạm phát, siết tín dụng 2011",
        start=date(2011, 2, 9),
        end=date(2012, 1, 6),
    ),
    CrisisWindow(
        key="2018", label="Điều chỉnh 2018", start=date(2018, 4, 9), end=date(2018, 7, 11)
    ),
    CrisisWindow(key="2020", label="COVID-19 2020", start=date(2020, 1, 22), end=date(2020, 3, 24)),
    CrisisWindow(
        key="2022",
        label="Trái phiếu doanh nghiệp 2022",
        start=date(2022, 4, 4),
        end=date(2022, 11, 15),
    ),
)


class CorrelationReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    tickers: list[str]
    matrix: list[list[float]]
    n_days: int
    period: Period | None
    highest_pair: tuple[str, str, float] | None
    mean_pairwise: float | None

    def plain_summary(self) -> str:
        if self.period is None or self.highest_pair is None or self.mean_pairwise is None:
            return summary("Chưa đủ phiên giao dịch chung để tính tương quan giữa các mã.")
        a, b, rho = self.highest_pair
        first = (
            f"Trong {self.n_days} phiên chung {self.period.text()}, cặp có tương quan lợi nhuận "
            f"ngày cao nhất là {a}–{b} ({number(rho)}), trung bình mọi cặp là "
            f"{number(self.mean_pairwise)}."
        )
        note = small_sample_note(self.n_days, "phiên chung")
        return summary(first, f"{note[:1].upper()}{note[1:]}." if note else "")

    def detail_lines(self) -> list[str]:
        return [
            f"{t}: "
            + ", ".join(
                f"{u} {number(v)}" for u, v in zip(self.tickers, row, strict=True) if u != t
            )
            for t, row in zip(self.tickers, self.matrix, strict=True)
        ]

    def warnings(self) -> list[str]:
        return small_sample_warning(self.n_days, "phiên chung")


def daily_returns(frames: Mapping[str, PriceFrame], *, how: str = "inner") -> pd.DataFrame:
    """Close-to-close returns per ticker, aligned on dates (``inner``: every ticker traded)."""
    closes = pd.concat({t: f.close for t, f in frames.items()}, axis=1, join=how)
    return closes.pct_change().iloc[1:]


def correlation_matrix(
    frames: Mapping[str, PriceFrame],
    *,
    as_of: date | None = None,
    lookback: int | None = DEFAULT_LOOKBACK,
) -> CorrelationReport:
    if len(frames) < 2:
        raise ValueError("need at least two tickers")
    tickers = sorted(frames)
    rets = daily_returns({t: truncate(frames[t], as_of) for t in tickers}).dropna()
    if lookback is not None:
        rets = rets.iloc[-lookback:]
    if len(rets) < 3:
        return CorrelationReport(
            tickers=tickers,
            matrix=[],
            n_days=len(rets),
            period=None,
            highest_pair=None,
            mean_pairwise=None,
        )
    corr = rets.corr().to_numpy()
    iu = np.triu_indices(len(tickers), k=1)
    upper = corr[iu]
    best = int(np.nanargmax(upper))
    return CorrelationReport(
        tickers=tickers,
        matrix=[[float(x) for x in row] for row in corr],
        n_days=len(rets),
        period=Period.of(rets.index),
        highest_pair=(tickers[iu[0][best]], tickers[iu[1][best]], float(upper[best])),
        mean_pairwise=float(np.nanmean(upper)),
    )


# ---------------------------------------------------------------- concentration


class ConcentrationReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    sector_shares: dict[str, float]
    hhi: float
    effective_sectors: float
    top_sector: str
    top_share: float
    unclassified: list[str]

    def plain_summary(self) -> str:
        first = (
            f"Ngành lớn nhất là {self.top_sector}, chiếm {fmt.pct(self.top_share, 0, signed=False)} "
            f"giá trị danh mục; chỉ số tập trung HHI là {number(self.hhi)} (tương đương "
            f"{number(self.effective_sectors, 1)} ngành có tỷ trọng bằng nhau, "
            f"{len(self.sector_shares)} ngành thực có)."
        )
        second = (
            f"Có {len(self.unclassified)} mã chưa phân ngành: {', '.join(self.unclassified)}."
            if self.unclassified
            else ""
        )
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        return [f"{s}: {fmt.pct(v, 1, signed=False)}" for s, v in self.sector_shares.items()]

    def warnings(self) -> list[str]:
        return []


def sector_concentration(
    weights: Mapping[str, float], sectors: Mapping[str, str]
) -> ConcentrationReport:
    """Sector shares, HHI and top sector of a portfolio (weights = values or fractions)."""
    total = float(sum(weights.values()))
    if total <= 0 or any(w < 0 for w in weights.values()):
        raise ValueError("weights must be non-negative with a positive sum")
    shares: dict[str, float] = {}
    held = {t: w for t, w in weights.items() if w > 0}
    for t, w in held.items():
        s = sectors.get(t) or UNKNOWN_SECTOR
        shares[s] = shares.get(s, 0.0) + w / total
    ordered = dict(sorted(shares.items(), key=lambda kv: (-kv[1], kv[0])))
    hhi = float(sum(v * v for v in ordered.values()))
    top, top_share = next(iter(ordered.items()))
    return ConcentrationReport(
        sector_shares=ordered,
        hhi=hhi,
        effective_sectors=1.0 / hhi,
        top_sector=top,
        top_share=top_share,
        unclassified=sorted(t for t in held if not sectors.get(t)),
    )


# ---------------------------------------------------------------- bootstrap


class BootstrapHorizon(BaseModel):
    model_config = ConfigDict(frozen=True)

    horizon: int
    p5: float
    p50: float
    p95: float
    n_loss: int
    n_paths: int
    n_independent_windows: int

    @property
    def small_sample(self) -> bool:
        return self.n_independent_windows < SMALL_SAMPLE


class BootstrapReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    tickers: list[str]
    weights: dict[str, float]
    period: Period
    n_days: int
    block: int
    seed: int
    horizons: list[BootstrapHorizon]

    def plain_summary(self, horizon: int | None = None) -> str:
        by = {h.horizon: h for h in self.horizons}
        h = by[horizon] if horizon is not None else self.horizons[-1]
        label = fmt.horizon_label(h.horizon)
        first = (
            f"Ghép lại ngẫu nhiên các đoạn {self.block} phiên lợi nhuận danh mục "
            f"{self.period.text()}, {fmt.count(h.n_loss)}/{fmt.count(h.n_paths)} đường mô phỏng "
            f"lỗ sau {label} ({fmt.pct(h.n_loss / h.n_paths, 0, signed=False)})."
        )
        second = f"Mức giữa {fmt.pct(h.p50)}, khoảng P5–P95 từ {fmt.pct(h.p5)} đến {fmt.pct(h.p95)}"
        if h.small_sample:
            second += (
                f"; lịch sử chỉ có {h.n_independent_windows} đoạn {label} không chồng nhau nên "
                "kết quả kém tin cậy"
            )
        return summary(first, second + ".")

    def detail_lines(self) -> list[str]:
        return [
            f"Sau {fmt.horizon_label(h.horizon)}: P5 {fmt.pct(h.p5)}, P50 {fmt.pct(h.p50)}, "
            f"P95 {fmt.pct(h.p95)}; {fmt.count(h.n_loss)}/{fmt.count(h.n_paths)} đường lỗ."
            for h in self.horizons
        ] + [
            f"Dữ liệu: {fmt.count(self.n_days)} phiên {self.period.text()}, khối {self.block} phiên, "
            f"seed {self.seed}, tỷ trọng cố định tái cân bằng mỗi ngày."
        ]

    def warnings(self) -> list[str]:
        if any(h.small_sample for h in self.horizons):
            return [f"Lịch sử ngắn so với mốc thời gian dài (dưới {SMALL_SAMPLE} đoạn độc lập)."]
        return []


def _normalise(weights: Mapping[str, float]) -> dict[str, float]:
    total = float(sum(weights.values()))
    if total <= 0 or any(w < 0 for w in weights.values()):
        raise ValueError("weights must be non-negative with a positive sum")
    return {t: w / total for t, w in sorted(weights.items()) if w > 0}


def portfolio_daily_returns(
    frames: Mapping[str, PriceFrame], weights: Mapping[str, float]
) -> pd.Series:
    """Daily return of a constant-weight portfolio on dates every holding traded."""
    w = _normalise(weights)
    missing = [t for t in w if t not in frames]
    if missing:
        raise KeyError(f"no price frame for {missing}")
    rets = daily_returns({t: frames[t] for t in w}).dropna()
    return rets @ pd.Series(w)


def block_bootstrap_paths(
    returns: np.ndarray, length: int, *, n_paths: int, block: int, seed: int
) -> np.ndarray:
    """``n_paths x length`` daily returns built from random consecutive blocks."""
    n = len(returns)
    block = min(block, n)
    rng = np.random.default_rng(seed)
    n_blocks = -(-length // block)
    starts = rng.integers(0, n - block + 1, size=(n_paths, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_paths, -1)[:, :length]
    return returns[idx]


def bootstrap_portfolio(
    frames: Mapping[str, PriceFrame],
    weights: Mapping[str, float],
    *,
    horizons: Sequence[int] = DEFAULT_BOOT_HORIZONS,
    n_paths: int = DEFAULT_PATHS,
    block: int = DEFAULT_BLOCK,
    seed: int = 0,
    as_of: date | None = None,
    lookback: int | None = None,
) -> BootstrapReport:
    hs = sorted(set(horizons))
    if not hs or hs[0] < 1 or n_paths < 1 or block < 1:
        raise ValueError("horizons, n_paths and block must be positive")
    port = portfolio_daily_returns({t: truncate(f, as_of) for t, f in frames.items()}, weights)
    if lookback is not None:
        port = port.iloc[-lookback:]
    if len(port) < SMALL_SAMPLE:
        raise ValueError(f"need at least {SMALL_SAMPLE} common sessions, got {len(port)}")
    paths = block_bootstrap_paths(
        port.to_numpy(dtype=float), hs[-1], n_paths=n_paths, block=block, seed=seed
    )
    growth = np.cumprod(1.0 + paths, axis=1)
    out = []
    for h in hs:
        total = growth[:, h - 1] - 1.0
        p5, p50, p95 = np.percentile(total, [5, 50, 95], method="linear")
        out.append(
            BootstrapHorizon(
                horizon=h,
                p5=float(p5),
                p50=float(p50),
                p95=float(p95),
                n_loss=int(np.count_nonzero(total < 0)),
                n_paths=n_paths,
                n_independent_windows=len(port) // h,
            )
        )
    period = Period.of(port.index)
    assert period is not None
    return BootstrapReport(
        tickers=sorted(_normalise(weights)),
        weights=_normalise(weights),
        period=period,
        n_days=len(port),
        block=block,
        seed=seed,
        horizons=out,
    )


# ---------------------------------------------------------------- crisis replay


class CrisisOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: bool = True
    window: CrisisWindow
    max_drawdown: float
    total_return: float
    n_sessions: int
    proxied: dict[str, str]


class CrisisResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    window: CrisisWindow
    outcome: CrisisOutcome | Unavailable


class CrisisReplayReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    weights: dict[str, float]
    results: list[CrisisResult]

    def plain_summary(self) -> str:
        done = [r for r in self.results if isinstance(r.outcome, CrisisOutcome)]
        if not done:
            return summary(
                "Chưa đủ lịch sử giá để dựng lại danh mục trong các giai đoạn khủng hoảng."
            )
        worst = min(done, key=lambda r: r.outcome.max_drawdown)  # type: ignore[union-attr]
        assert isinstance(worst.outcome, CrisisOutcome)
        first = (
            f"Dựng lại với tỷ trọng hiện tại, {len(done)}/{len(self.results)} giai đoạn khủng hoảng có "
            f"đủ dữ liệu; mức giảm sâu nhất là {fmt.pct(worst.outcome.max_drawdown)} trong "
            f"{worst.window.label} ({fmt.month(worst.window.start)}–{fmt.month(worst.window.end)})."
        )
        missing = [r.window.key for r in self.results if not isinstance(r.outcome, CrisisOutcome)]
        second = f"Thiếu dữ liệu cho giai đoạn {', '.join(missing)}." if missing else ""
        return summary(first, second)

    def detail_lines(self) -> list[str]:
        lines = []
        for r in self.results:
            w = r.window
            head = f"{w.label} ({fmt.day(w.start)}–{fmt.day(w.end)})"
            if isinstance(r.outcome, CrisisOutcome):
                o = r.outcome
                proxy = (
                    "; dùng thay: " + ", ".join(f"{t} → {p}" for t, p in o.proxied.items())
                    if o.proxied
                    else ""
                )
                lines.append(
                    f"{head}: giảm sâu nhất {fmt.pct(o.max_drawdown)}, cả giai đoạn "
                    f"{fmt.pct(o.total_return)}, {o.n_sessions} phiên{proxy}."
                )
            else:
                lines.append(f"{head}: {r.outcome.reason}")
        return lines

    def warnings(self) -> list[str]:
        return [
            "Giai đoạn khủng hoảng là đỉnh–đáy xấp xỉ của VN-Index; mỗi giai đoạn chỉ là 1 lần."
        ]


def max_drawdown(values: np.ndarray) -> float:
    """Largest peak-to-trough fall of a value path (<= 0)."""
    if len(values) == 0:
        return 0.0
    return float(np.min(values / np.maximum.accumulate(values) - 1.0))


def _covers(frame: PriceFrame, w: CrisisWindow) -> bool:
    start, end = frame.start, frame.end
    return (
        start is not None
        and end is not None
        and start <= w.start + COVERAGE_SLACK
        and end >= w.end - COVERAGE_SLACK
    )


def replay_window(
    frames: Mapping[str, PriceFrame],
    weights: Mapping[str, float],
    window: CrisisWindow,
    proxies: Mapping[str, str] | None = None,
) -> CrisisOutcome | Unavailable:
    w = _normalise(weights)
    used: dict[str, PriceFrame] = {}
    proxied: dict[str, str] = {}
    missing: list[str] = []
    for t in w:
        own = frames.get(t)
        if own is not None and _covers(own, window):
            used[t] = own
            continue
        proxy = (proxies or {}).get(t)
        pf = frames.get(proxy) if proxy else None
        if proxy and pf is not None and _covers(pf, window):
            used[t] = pf
            proxied[t] = proxy
        else:
            missing.append(t)
    if missing:
        return Unavailable(reason=f"Thiếu lịch sử giá trong giai đoạn này: {', '.join(missing)}.")
    lo, hi = pd.Timestamp(window.start), pd.Timestamp(window.end)
    closes = (
        pd.concat({t: f.close.loc[lo:hi] for t, f in used.items()}, axis=1).sort_index().ffill()
    )
    closes = closes.dropna()
    if len(closes) < 2:
        return Unavailable(reason="Không đủ phiên giao dịch chung trong giai đoạn này.")
    rel = closes / closes.iloc[0]
    value = (rel * pd.Series(w)).sum(axis=1).to_numpy(dtype=float)
    return CrisisOutcome(
        window=window,
        max_drawdown=max_drawdown(value),
        total_return=float(value[-1] / value[0] - 1.0),
        n_sessions=len(value),
        proxied=proxied,
    )


def crisis_replay(
    frames: Mapping[str, PriceFrame],
    weights: Mapping[str, float],
    *,
    proxies: Mapping[str, str] | None = None,
    windows: Sequence[CrisisWindow] = CRISIS_WINDOWS,
) -> CrisisReplayReport:
    """Buy-and-hold replay of today's weights in each crisis window (own or proxy history)."""
    return CrisisReplayReport(
        weights=_normalise(weights),
        results=[
            CrisisResult(window=w, outcome=replay_window(frames, weights, w, proxies))
            for w in windows
        ],
    )
