"""Pick the notable facts about a ticker/index and tell them as short plain-Vietnamese stories.

Each story is one headline (<= 120 chars, passes ``check_plain_language``) plus its evidence: the
number of precedents, how many ended higher, the most recent one and the worst dip along the way.
Stories describe what happened before; they never forecast or advise. Precedents are the
ticker's analogs at a 60-session horizon (``BaseRateReport.analogs``).
"""

from __future__ import annotations

import math
from datetime import date
from typing import Literal

from pydantic import BaseModel

from src.stats import _format as fmt
from src.stats.language import check_plain_language
from src.stats.momentum import ChaseOutcome, MomentumReport
from src.stats.report import SMALL_SAMPLE

StoryKind = Literal[
    "my_habit",
    "my_position",
    "hot_run",
    "deep_drop",
    "hard_exit",
    "cheap_dear",
    "wild",
    "basis",
    "calm",
    "no_history",
]

PRIORITY: tuple[StoryKind, ...] = (
    "my_habit",
    "my_position",
    "hot_run",
    "deep_drop",
    "basis",
    "hard_exit",
    "cheap_dear",
    "wild",
)

MAX_HEADLINE = 120
PRECEDENT_HORIZON = 60
HABIT_MIN_CHASES = 3
HABIT_LAST_CHASES = 5
DEEP_DROP_PCT = 0.10
BASIS_LOW_PCT = 0.10
BASIS_HIGH_PCT = 0.90
HARD_EXIT_SESSIONS = 5
CHEAP_PCT = 0.20
DEAR_PCT = 0.80
WILD_REGIME = "cao"

Numbers = dict[str, float | int | str | None]


def _about(sessions: int) -> str:
    return f"khoảng {fmt.horizon_label(sessions)}"


_AFTER = f"sau {_about(PRECEDENT_HORIZON)}"


class Precedent(BaseModel):
    entry_date: date
    ret: float
    max_drawdown: float  # <= 0


class StoryEvidence(BaseModel):
    n: int
    wins: int | None
    last_date: date | None
    worst_dip: float | None
    small_sample: bool


class Story(BaseModel):
    kind: StoryKind
    headline: str
    evidence: StoryEvidence | None
    personal: bool
    numbers: Numbers


class BasisInput(BaseModel):
    current: float
    percentile: float  # 0..1
    samples: int


class StoryInputs(BaseModel):
    subject: str
    precedents: list[Precedent] = []
    momentum: MomentumReport | None = None
    drawdown: float | None = None
    drawdown_percentile: float | None = None
    pe_percentile: float | None = None
    vol_regime: str | None = None
    exit_sessions: int | None = None
    held: bool = False
    pnl: float | None = None
    typical_drawdown: float | None = None
    chases: list[ChaseOutcome] = []
    basis: BasisInput | None = None


def _tenths(share: float) -> str:
    """``0.96 -> "9/10"``, ``1.0 -> "mọi"``: floor, so the claim is never overstated."""
    k = math.floor(share * 10 + 1e-9)
    return "mọi" if k >= 10 else f"{k}/10"


def _abs_pct(x: float) -> str:
    return fmt.pct(abs(x), 0, signed=False)


def _fit(*candidates: str) -> str:
    """First candidate that fits ``MAX_HEADLINE`` (later ones drop detail kept in ``evidence``)."""
    for text in candidates:
        if len(text) <= MAX_HEADLINE:
            return check_plain_language(text)
    raise ValueError(f"headline longer than {MAX_HEADLINE} chars: {candidates[-1]}")


def _precedent_evidence(ps: list[Precedent]) -> StoryEvidence:
    return StoryEvidence(
        n=len(ps),
        wins=sum(p.ret > 0 for p in ps),
        last_date=max(p.entry_date for p in ps),
        worst_dip=min(p.max_drawdown for p in ps),
        small_sample=len(ps) < SMALL_SAMPLE,
    )


def _with_precedents(situation: str, ev: StoryEvidence) -> str:
    short = f"{situation} {ev.wins}/{ev.n} lần trước giá cao hơn {_AFTER}"
    if ev.worst_dip is not None and ev.worst_dip < 0:
        return _fit(f"{short}, có lần giảm thêm tới {_abs_pct(ev.worst_dip)}.", f"{short}.")
    return _fit(f"{short}.")


def _habit(inp: StoryInputs) -> Story | None:
    if not (inp.momentum and inp.momentum.is_hot and len(inp.chases) >= HABIT_MIN_CHASES):
        return None
    last = sorted(inp.chases, key=lambda c: c.buy_date)[-HABIT_LAST_CHASES:]
    ev = StoryEvidence(
        n=len(last),
        wins=sum(c.ret > 0 for c in last),
        last_date=last[-1].buy_date,
        worst_dip=min(c.ret for c in last),
        small_sample=len(last) < SMALL_SAMPLE,
    )
    assert ev.worst_dip is not None
    # Chases younger than 60 sessions are measured up to today; say so instead of hiding them.
    open_chases = sum(not c.complete for c in last)
    note = (
        f" ({open_chases} lần chưa đủ {fmt.horizon_label(PRECEDENT_HORIZON)})"
        if open_chases
        else ""
    )
    short = (
        f"{inp.subject} đang tăng nóng. {ev.wins}/{ev.n} lần mua đuổi gần nhất của anh/chị "
        f"có lãi {_AFTER}{note}"
    )
    tail = f", có lần lỗ tới {_abs_pct(ev.worst_dip)}." if ev.worst_dip < 0 else "."
    return Story(
        kind="my_habit",
        headline=_fit(short + tail, f"{short}."),
        evidence=ev,
        personal=True,
        numbers={
            "chases": ev.n,
            "open_chases": open_chases,
            "wins": ev.wins,
            "worst_ret": ev.worst_dip,
            "last_buy_date": ev.last_date.isoformat() if ev.last_date else None,
            "current_return": inp.momentum.current_return,
        },
    )


def _basis(inp: StoryInputs) -> Story | None:
    b = inp.basis
    if b is None or BASIS_LOW_PCT < b.percentile < BASIS_HIGH_PCT:
        return None
    high = b.percentile >= BASIS_HIGH_PCT
    side, share = ("cao", b.percentile) if high else ("thấp", 1 - b.percentile)
    value = f"{abs(b.current):.1f}".replace(".", ",")
    sign = "+" if b.current > 0 else fmt.MINUS if b.current < 0 else ""
    headline = _fit(
        f"Basis {inp.subject} đang {side} hơn {_tenths(share)} lần trước ({sign}{value} điểm), "
        f"so với {fmt.count(b.samples)} phiên."
    )
    return Story(
        kind="basis",
        headline=headline,
        evidence=StoryEvidence(
            n=b.samples,
            wins=None,
            last_date=None,
            worst_dip=None,
            small_sample=b.samples < SMALL_SAMPLE,
        ),
        personal=False,
        numbers={"basis": b.current, "percentile": b.percentile, "samples": b.samples},
    )


def _situation(kind: StoryKind, inp: StoryInputs) -> tuple[str, Numbers] | None:
    """Situation sentence and source numbers for the kinds whose evidence is the precedents."""
    s = inp.subject
    m = inp.momentum
    if kind == "my_position":
        if not (inp.held and inp.pnl is not None and inp.pnl < 0):
            return None
        if inp.typical_drawdown is None:
            return None
        where = "vẫn trong" if inp.pnl >= inp.typical_drawdown else "sâu hơn"
        return (
            f"Anh/chị đang lỗ {fmt.pct(inp.pnl, 1, signed=False)}, {where} mức thường gặp.",
            {"pnl": inp.pnl, "typical_drawdown": inp.typical_drawdown},
        )
    if kind == "hot_run":
        if not (m and m.is_hot and m.current_return > 0):
            return None
        return (
            f"{s} tăng nóng {fmt.pct(m.current_return, signed=False)} trong {_about(m.window)}.",
            {
                "current_return": m.current_return,
                "percentile": m.current_percentile,
                "window": m.window,
            },
        )
    if kind == "deep_drop":
        p = inp.drawdown_percentile
        if p is None or p > DEEP_DROP_PCT:
            return None
        text = (
            f"{s} đang thấp hơn đỉnh {_abs_pct(inp.drawdown)}, mức hiếm gặp."
            if inp.drawdown is not None
            else f"{s} đang ở mức giảm từ đỉnh hiếm gặp."
        )
        return text, {"drawdown": inp.drawdown, "percentile": p}
    if kind == "hard_exit":
        if not (inp.held and inp.exit_sessions is not None):
            return None
        if inp.exit_sessions < HARD_EXIT_SESSIONS:
            return None
        return (
            f"Bán hết {s} cần khoảng {fmt.count(inp.exit_sessions)} phiên.",
            {"exit_sessions": inp.exit_sessions},
        )
    if kind == "cheap_dear":
        p = inp.pe_percentile
        if p is None or CHEAP_PCT < p < DEAR_PCT:
            return None
        side, share = ("đắt", p) if p >= DEAR_PCT else ("rẻ", 1 - p)
        return (
            f"{s} đang {side} hơn {_tenths(share)} thời gian trước đây.",
            {"pe_percentile": p},
        )
    if kind == "wild":
        if inp.vol_regime != WILD_REGIME:
            return None
        return f"{s} đang dao động mạnh hơn thường lệ.", {"vol_regime": inp.vol_regime}
    raise AssertionError(kind)


def _story(kind: StoryKind, inp: StoryInputs) -> Story | None:
    if kind == "my_habit":
        return _habit(inp)
    if kind == "basis":
        return _basis(inp)
    if not inp.precedents:
        return None
    found = _situation(kind, inp)
    if found is None:
        return None
    situation, numbers = found
    ev = _precedent_evidence(inp.precedents)
    assert ev.last_date is not None
    return Story(
        kind=kind,
        headline=_with_precedents(situation, ev),
        evidence=ev,
        personal=kind == "my_position",
        numbers={
            **numbers,
            "n": ev.n,
            "wins": ev.wins,
            "worst_dip": ev.worst_dip,
            "last_date": ev.last_date.isoformat(),
        },
    )


def build_stories(inp: StoryInputs, *, limit: int = 3) -> list[Story]:
    """Up to ``limit`` stories in ``PRIORITY`` order; one ``calm``/``no_history`` story if none."""
    out = [s for kind in PRIORITY if (s := _story(kind, inp)) is not None][:limit]
    if out:
        return out
    if not inp.precedents and inp.basis is None:
        kind: StoryKind = "no_history"
        headline = "Chưa đủ lịch sử để so sánh."
    else:
        kind = "calm"
        headline = f"Không có gì khác thường so với lịch sử của {inp.subject}."
    return [Story(kind=kind, headline=_fit(headline), evidence=None, personal=False, numbers={})]
