"""A-09 / A-10 / A-11: plan rules and orchestration live in thesis.plan_service.

Covers create_plan level validation, suggest_for_ticker (quote fallback, 120-session
horizon, tick rounding, typed errors), evaluate_one and evaluate_open_sorted.
"""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.market.baserate import BaseRateReport, Outcome
from src.thesis.plan_service import (
    InvalidPlanLevelsError,
    NewBelief,
    PlanCheckService,
    PlanSourceUnavailableError,
    UnknownTickerError,
    create_plan,
    plan_view,
    require_known_ticker,
    suggest_for_ticker,
    validate_plan_levels,
)

TODAY = date(2026, 11, 10)


def _report(t: str) -> BaseRateReport:
    o = Outcome(120, 10, 0.6, 0.6, 0.5, 0.1, 0.5, 0.7, 0.08, -0.1, 0.25, 0.02, -0.10)
    return BaseRateReport(
        ticker=t,
        as_of=TODAY,
        state={"valuation": "cheap", "trend": "below_both"},
        matched_on=("valuation",),
        dropped=(),
        matching_days=30,
        outcomes={120: o},
        analogs=[],
        suggestion="NGHIENG_MUA",
        confidence="trung_binh",
        history_from=None,
    )


class _BR:
    async def analyze(self, t: str) -> BaseRateReport:
        return _report(t)


class _Quotes:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def get_quote(self, t: str) -> object:
        if self.fail:
            raise RuntimeError("quote down")
        return SimpleNamespace(ticker=t, settled_price=30_000.0)

    async def get_bulk_quotes(self, ts: list[str]) -> list[object]:
        return [SimpleNamespace(ticker=t, settled_price=26_000.0) for t in ts]


# ── validation ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("entry", "stop", "target", "msg"),
    [
        (30_000, 31_000, None, "Stop-loss phải thấp hơn Entry."),
        (30_000, 30_000, None, "Stop-loss phải thấp hơn Entry."),
        (30_000, None, 29_000, "Target phải cao hơn Entry."),
    ],
)
def test_validate_plan_levels_rejects(entry, stop, target, msg) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(InvalidPlanLevelsError, match=msg):
        validate_plan_levels(entry, stop, target)


def test_validate_plan_levels_accepts_partial_and_consistent() -> None:
    validate_plan_levels(30_000, 27_000, 36_000)
    validate_plan_levels(None, 27_000, 26_000)  # no entry: nothing to compare against
    validate_plan_levels(30_000, None, None)


@pytest.mark.asyncio
async def test_create_plan_enforces_stop_below_entry(session) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(InvalidPlanLevelsError):
        await create_plan(
            session,
            user_id="u1",
            ticker="HPG",
            title="x",
            entry_price=30_000,
            stop_price=31_000,
            target_price=None,
            review_by=None,
            beliefs=[],
            events=[],
            today=TODAY,
        )


def test_require_known_ticker() -> None:
    assert require_known_ticker(" hpg ") == "HPG"
    with pytest.raises(UnknownTickerError, match="Không có Ticker 'ZZZZZ'."):
        require_known_ticker("zzzzz")


# ── suggest ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_suggest_uses_quote_when_no_entry_and_rounds_to_tick() -> None:
    sug = await suggest_for_ticker(
        "hpg", None, quote_service=_Quotes(), baserate_service=_BR(), today=TODAY
    )
    assert sug.ticker == "HPG" and sug.entry_price == 30_000.0
    assert sug.levels.stop_price == 26_400 and sug.levels.target_price == 32_400
    assert sug.episodes == 10
    now = {t["key"]: t["now"] for t in sug.templates}
    assert now["gia_re"] == "dung" and now["xu_huong_len"] == "sai"


@pytest.mark.asyncio
async def test_suggest_errors_are_typed() -> None:
    with pytest.raises(UnknownTickerError):
        await suggest_for_ticker(
            "ZZZZZ", None, quote_service=_Quotes(), baserate_service=_BR(), today=TODAY
        )
    with pytest.raises(PlanSourceUnavailableError) as qerr:
        await suggest_for_ticker(
            "HPG", None, quote_service=_Quotes(fail=True), baserate_service=_BR(), today=TODAY
        )
    assert qerr.value.source == "quote" and isinstance(qerr.value.__cause__, RuntimeError)

    class _BadBR:
        async def analyze(self, t: str) -> BaseRateReport:
            raise RuntimeError("ohlcv down")

    with pytest.raises(PlanSourceUnavailableError) as berr:
        await suggest_for_ticker(
            "HPG", 30_000, quote_service=_Quotes(), baserate_service=_BadBR(), today=TODAY
        )
    assert berr.value.source == "baserate"


# ── evaluate_one / evaluate_open_sorted ─────────────────────────────────────


async def _plan(session, ticker: str, entry: float, stop: float, user: str = "u1"):  # type: ignore[no-untyped-def]
    return await create_plan(
        session,
        user_id=user,
        ticker=ticker,
        title=ticker,
        entry_price=entry,
        stop_price=stop,
        target_price=None,
        review_by=TODAY + timedelta(days=100),
        beliefs=[NewBelief("", "gia_re")],
        events=[],
        today=TODAY,
    )


@pytest.mark.asyncio
async def test_evaluate_one_scopes_by_user_and_id(session) -> None:  # type: ignore[no-untyped-def]
    mine = await _plan(session, "HPG", 30_000, 27_000)
    other = await _plan(session, "VNM", 70_000, 65_000, user="u2")
    svc = PlanCheckService(session, _Quotes(), None)

    found = await svc.evaluate_one(mine.id, "u1", TODAY)
    assert found is not None
    view = plan_view(*found)
    assert view["id"] == mine.id and view["entry_price"] == 30_000 and view["price"] == 26_000.0
    assert await svc.evaluate_one(other.id, "u1", TODAY) is None
    assert await svc.evaluate_one(999_999, "u1", TODAY) is None


@pytest.mark.asyncio
async def test_evaluate_open_sorted_puts_red_first(session) -> None:  # type: ignore[no-untyped-def]
    await _plan(session, "AAA", 20_000, 10_000)  # price 26k: above stop → not red
    await _plan(session, "HPG", 30_000, 27_000)  # price 26k: stop hit → red
    rows = await PlanCheckService(session, _Quotes(), None).evaluate_open_sorted(TODAY, "u1")
    assert [p.ticker for p, _, _ in rows][0] == "HPG"
    assert rows[0][1].light == "do"


# ── explain_plan ────────────────────────────────────────────────────────────


class _Explainer:
    def __init__(self) -> None:
        self.calls: list[tuple[dict, object]] = []

    async def explain(self, plan, baserate):  # type: ignore[no-untyped-def]
        self.calls.append((plan, baserate))
        return "explained"


@pytest.mark.asyncio
async def test_explain_plan_feeds_view_and_baserate_facts(session) -> None:  # type: ignore[no-untyped-def]
    from src.ai.agents.plan_explainer import BaseRateFacts
    from src.thesis.plan_service import explain_plan

    p = await _plan(session, "HPG", 30_000, 27_000)
    ex = _Explainer()
    svc = PlanCheckService(session, _Quotes(), None)

    out = await explain_plan(svc, p.id, "u1", TODAY, baserate_service=_BR(), explainer=ex)

    assert out == "explained"
    [(plan, facts)] = ex.calls
    assert plan["id"] == p.id and plan["light"] == "do"
    assert isinstance(facts, BaseRateFacts) and facts.outcomes[0].horizon == 120


@pytest.mark.asyncio
async def test_explain_plan_without_baserate_and_not_found(session) -> None:  # type: ignore[no-untyped-def]
    from src.thesis.plan_service import PlanNotFoundError, explain_plan

    class _BadBR:
        async def analyze(self, t: str) -> BaseRateReport:
            raise RuntimeError("ohlcv down")

    p = await _plan(session, "HPG", 30_000, 27_000)
    ex = _Explainer()
    svc = PlanCheckService(session, _Quotes(), None)
    await explain_plan(svc, p.id, "u1", TODAY, baserate_service=_BadBR(), explainer=ex)
    assert ex.calls[0][1] is None

    with pytest.raises(PlanNotFoundError, match="Không tìm thấy Plan."):
        await explain_plan(svc, 999_999, "u1", TODAY, baserate_service=_BR(), explainer=ex)
