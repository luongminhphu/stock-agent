"""PR 2E — PreTradeService builds a Base rate card (no verdict, no buy/sell signal).

Statistics come from a real market.StatsService over synthetic candles; the AI agent is either
a stub (``explain``) or the real PreTradeAgent over a fake client. Position / thesis / sizing /
persistence are stubbed on the instance.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.ai.agents.pretrade import PreTradeAgent
from src.ai.schemas import PreTradeCheckOutput, PretradeExplanation
from src.stats.language import find_forbidden
from src.thesis.pretrade_card import CARD_MARKER, BaseRateCard
from src.thesis.pretrade_service import PreTradeService
from tests.thesis.stats_fakes import stats_service

PRICE = 27_500.0


def _quote(price: float = PRICE) -> MagicMock:
    q = MagicMock()
    q.price = price
    q.change_pct = 0.5
    return q


def _position(qty: float = 3000, avg_cost: float = 25_000.0) -> MagicMock:
    p = MagicMock()
    p.qty = qty
    p.avg_cost = avg_cost
    return p


def _service(
    *,
    position: Any | None = None,
    agent: Any | None = None,
    sizing: Any | None = None,
    thesis: Any | None = None,
    tcs: Any | None = None,
    stats: Any | None = "real",
) -> PreTradeService:
    qs = AsyncMock()
    qs.get_quote.return_value = _quote()
    if agent is None:
        agent = AsyncMock()
        agent.explain.return_value = None
    svc = PreTradeService(
        session=MagicMock(),
        quote_service=qs,
        pretrade_agent=agent,
        ticker_context_service=tcs,
        stats_service=stats_service() if stats == "real" else stats,
    )
    svc._fetch_open_position = AsyncMock(return_value=position)  # type: ignore[method-assign]
    svc._fetch_active_thesis = AsyncMock(return_value=thesis)  # type: ignore[method-assign]
    svc._compute_sizing = AsyncMock(return_value=sizing)  # type: ignore[method-assign]
    svc._persist_advice = AsyncMock(return_value=42)  # type: ignore[method-assign]
    return svc


def _sizing(cap_reason: str = "risk", max_qty: int = 500) -> MagicMock:
    s = MagicMock()
    s.cap_reason = cap_reason
    s.max_qty = max_qty
    s.to_note.return_value = f"Tối đa {max_qty} cp"
    return s


class FakeClient:
    def __init__(self, *answers: PretradeExplanation) -> None:
        self.answers = list(answers)
        self.calls = 0

    async def chat(self, **_: Any) -> PretradeExplanation:
        self.calls += 1
        return self.answers.pop(0)


# ---------------------------------------------------------------------------
# Card content
# ---------------------------------------------------------------------------


async def test_card_has_n_period_and_percentiles() -> None:
    svc = _service(position=_position())
    card = await svc.check_card("fpt", "u1", intended_action="SELL", quantity=1000)

    assert isinstance(card, BaseRateCard) and card.ticker == "FPT"
    assert str(card.intended_action) == "SELL" and card.quantity == 1000
    base = card.stats["baserate"]
    assert base.available, base.reason
    assert card.state_label and "MA50" in card.state_label and "MA200" in card.state_label
    main = next(h for h in base.data["horizons"] if h["horizon"] == 20)
    assert main["n_episodes"] > 0
    assert main["period_start"] and main["period_end"]
    assert None not in (main["p10"], main["p50"], main["p90"])
    assert any("P10" in line and "P90" in line for line in base.detail)
    assert card.summary == base.summary and "Từ " in card.summary and "lần" in card.summary
    assert find_forbidden(card.summary) == []
    for kind in ("drawdown", "liquidity", "vol_regime"):
        assert card.stats[kind].available, (kind, card.stats[kind].reason)
    # sessions to exit the intended quantity (1000 cp × price)
    liq = card.stats["liquidity"].data
    assert liq["exit_position_value"] == pytest.approx(1000 * PRICE)
    assert isinstance(liq["exit_sessions"], int)
    assert svc.last_card is card and svc.last_advice_id == 42


async def test_no_verdict_anywhere_in_output() -> None:
    svc = _service(position=_position())
    legacy = await svc.check("FPT", "u1", intended_action="HOLD")
    dumped = json.dumps(legacy.model_dump(mode="json"), ensure_ascii=False)
    assert "BULLISH" not in dumped and "BEARISH" not in dumped
    assert legacy.verdict == "NEUTRAL" and legacy.confidence == 0.0
    card = legacy.base_rate_card
    assert card is not None
    assert "verdict" not in card and "proceed_recommendation" not in card
    assert card["stats"]["baserate"]["available"] is True


async def test_stats_unwired_still_returns_card() -> None:
    svc = _service(stats=None)
    svc._stats = lambda: None  # type: ignore[method-assign]
    card = await svc.check_card("FPT", "u1")
    assert not card.stats["baserate"].available
    assert card.summary.startswith("Chưa có Base rate cho FPT")
    assert card.explanation.source == "fallback"


# ---------------------------------------------------------------------------
# Deterministic risk checks (kept from P1 / Wave 8.2)
# ---------------------------------------------------------------------------


async def test_sell_without_position_is_blocked() -> None:
    svc = _service(position=None)
    legacy = await svc.check("hpg", "u1", intended_action="SELL", quantity=1000)
    assert str(legacy.intended_action) == "SELL"
    assert legacy.proceed_recommendation is False
    assert any("Không có Position" in b for b in legacy.blocking_issues)
    svc._compute_sizing.assert_not_awaited()  # selling never sizes
    card = svc.last_card
    assert card is not None and [r.code for r in card.blocking] == ["no_position"]


async def test_reduce_full_quantity_is_blocked() -> None:
    svc = _service(position=_position(qty=1000))
    legacy = await svc.check("FPT", "u1", intended_action="REDUCE", quantity=1000)
    assert legacy.proceed_recommendation is False
    assert any("bán toàn bộ" in b for b in legacy.blocking_issues)


async def test_averaging_down_is_blocked() -> None:
    svc = _service(position=_position(), sizing=_sizing("averaging_down_blocked"))
    card = await svc.check_card("FPT", "u1", intended_action="BUY", quantity=100)
    assert [r.code for r in card.blocking] == ["averaging_down"]
    assert card.to_legacy_output().proceed_recommendation is False


async def test_quantity_above_sizing_cap_warns_without_blocking() -> None:
    svc = _service(sizing=_sizing(max_qty=500))
    card = await svc.check_card("FPT", "u1", quantity=800)
    assert any(r.code == "above_sizing_cap" and r.level == "warn" for r in card.risk_checks)
    assert card.blocking == [] and card.sizing_note == "Tối đa 500 cp"
    assert card.to_legacy_output().proceed_recommendation is True


async def test_default_action_is_buy_and_runs_sizing() -> None:
    svc = _service()
    card = await svc.check_card("FPT", "u1")
    assert str(card.intended_action) == "BUY"
    svc._compute_sizing.assert_awaited_once()


async def test_invalid_action_rejected() -> None:
    with pytest.raises(ValueError, match="intended_action"):
        await _service().check("FPT", "u1", intended_action="SHORT")


async def test_ticker_context_quote_is_used() -> None:
    tcs = AsyncMock()
    tcs.get.return_value = SimpleNamespace(quote=_quote(30_000.0))
    svc = _service(tcs=tcs, position=_position())
    card = await svc.check_card("FPT", "u1", intended_action="SELL")
    tcs.get.assert_awaited_once_with("FPT")
    svc._quote_service.get_quote.assert_not_awaited()
    assert card.price == 30_000.0
    # SELL without quantity: exit time of the whole Position (3000 cp)
    assert card.stats["liquidity"].data["exit_position_value"] == pytest.approx(90_000_000.0)


# ---------------------------------------------------------------------------
# AI explanation: validator + fallback
# ---------------------------------------------------------------------------


async def test_ai_forecast_text_falls_back_to_deterministic_summary() -> None:
    bad = PretradeExplanation(summary="FPT sẽ tăng mạnh sau 1 tháng.", points=[])
    client = FakeClient(bad, bad)
    svc = _service(agent=PreTradeAgent(client))  # type: ignore[arg-type]
    card = await svc.check_card("FPT", "u1")
    assert client.calls == 2  # one stricter retry, then dropped
    assert card.explanation.source == "fallback"
    assert card.explanation.summary == card.summary
    assert "sẽ tăng" not in json.dumps(card.model_dump(mode="json"), ensure_ascii=False)
    assert all(find_forbidden(p) == [] for p in card.explanation.points)


async def test_valid_ai_explanation_is_used_and_gets_numbers_only() -> None:
    good = PretradeExplanation(
        summary="Ở trạng thái này, phần lớn các lần trước giá cao hơn sau 1 tháng.",
        points=["Mẫu đủ lớn để tham khảo."],
    )
    agent = AsyncMock()
    agent.explain.return_value = good
    svc = _service(agent=agent)
    card = await svc.check_card("FPT", "u1", quantity=100)
    assert card.explanation.source == "ai" and card.explanation.summary == good.summary
    facts = agent.explain.await_args.args[0]
    assert facts["ticker"] == "FPT" and facts["intended_action"] == "BUY"
    assert "horizons" in facts["baserate"] and "explanation" not in facts
    json.dumps(facts, ensure_ascii=False)  # plain data only


async def test_stub_returning_forbidden_text_is_still_rejected() -> None:
    agent = AsyncMock()
    agent.explain.return_value = PretradeExplanation(summary="Ổn.", points=["Nên mua ngay."])
    card = await _service(agent=agent).check_card("FPT", "u1")
    assert card.explanation.source == "fallback"


async def test_ai_failure_keeps_card() -> None:
    agent = AsyncMock()
    agent.explain.side_effect = TimeoutError("ai down")
    card = await _service(agent=agent).check_card("FPT", "u1")
    assert card.explanation.source == "fallback" and card.stats["baserate"].available


# ---------------------------------------------------------------------------
# Thesis invalidation + persistence
# ---------------------------------------------------------------------------


async def test_thesis_invalidation_rules_on_card() -> None:
    thesis = SimpleNamespace(
        ticker="FPT",
        assumptions=[
            SimpleNamespace(description="Giá đang trong xu hướng đi lên", check_key="xu_huong_len"),
            SimpleNamespace(description="Ban lãnh đạo giữ lời hứa", check_key=None),
        ],
    )
    card = await _service(thesis=thesis).check_card("FPT", "u1")
    trend, free = card.invalidation
    assert trend.quantified and trend.status in ("triggered", "not_triggered")
    assert trend.rule is not None and trend.rule["condition"]["type"] == "and"
    assert not free.quantified and free.status == "unquantified"
    assert "chưa định lượng" in free.summary
    if trend.triggered:
        assert any(r.code == "thesis_invalidation" for r in card.risk_checks)


async def test_persist_advice_writes_marker_not_verdict() -> None:
    svc = _service(position=None)
    svc._persist_advice = PreTradeService._persist_advice.__get__(svc)  # type: ignore[method-assign]
    logged: dict[str, Any] = {}

    class FakeDecisionService:
        def __init__(self, *_a: Any, **_k: Any) -> None: ...

        async def log_pretrade_advice(self, **kw: Any) -> Any:
            logged.update(kw)
            return SimpleNamespace(id=7)

    import src.thesis.decision_service as ds

    orig = ds.DecisionService
    ds.DecisionService = FakeDecisionService  # type: ignore[misc,assignment]
    try:
        legacy = await svc.check("FPT", "u1", intended_action="SELL")
    finally:
        ds.DecisionService = orig  # type: ignore[misc]
    assert isinstance(legacy, PreTradeCheckOutput) and svc.last_advice_id == 7
    assert logged["verdict"] == CARD_MARKER and logged["confidence"] == 0.0
    assert logged["proceed"] is False and logged["intended_action"] == "SELL"
    assert "Base rate card" in logged["rationale"] and "{" not in logged["rationale"]
