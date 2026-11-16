"""ContextBuilder / InvestorProfileService with injected domain sources (ai-no-domain).

The expected strings below were captured from the pre-refactor ContextBuilder (which
imported thesis/portfolio directly) fed with the same data — they pin the prompt text
byte-for-byte across the port refactor.
"""

from __future__ import annotations

import contextlib
import datetime
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

import src.ai.context_builder as mod
from src.ai.context_builder import ContextBuilder, render_for_agent
from src.ai.context_ports import DomainContextSources
from src.ai.memory.investor_profile import InvestorProfileService, _parse_json_list
from src.portfolio.models import PortfolioContext, PositionSummary
from src.thesis.health_snapshot import ThesisHealthSnapshot
from src.thesis.models import ThesisDirection

USER = "u1"


class _FakeSession:
    """Only what ContextBuilder.build() touches: a SAVEPOINT context manager."""

    def __init__(self) -> None:
        self.savepoints = 0

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> AsyncIterator[None]:
        self.savepoints += 1
        yield


def _snap(ticker: str, flag: str) -> ThesisHealthSnapshot:
    return ThesisHealthSnapshot(
        thesis_id="1",
        ticker=ticker,
        title=f"{ticker} thesis",
        direction="BULLISH",
        health_score=0.3,
        days_since_review=9,
        distance_to_stop_pct=4.2,
        assumptions_total=3,
        assumptions_invalidated=1,
        last_verdict="WEAKENING",
        urgency_flag=flag,
        stop_loss=25000.0,
    )


@dataclass(frozen=True)
class _Brief:
    ticker: str
    direction: str | None
    summary: str | None


@dataclass(frozen=True)
class _Decision:
    key_lesson: str | None
    pattern_detected: str | None
    decision_at: datetime.datetime | None
    outcome_evaluated_at: datetime.datetime | None
    has_verdict: bool
    is_correct: bool


@dataclass(frozen=True)
class _Exposure:
    sector: str | None
    qty: float | None
    avg_cost: float | None


@dataclass
class FakeThesisSource:
    health_fails: bool = False
    decisions: list[_Decision] = field(default_factory=list)
    active_count: int = 0
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def health_snapshots(
        self,
        session: Any,
        user_id: str,
        *,
        ticker_context_service: Any | None,
        quote_service: Any | None,
    ) -> list[ThesisHealthSnapshot]:
        self.calls.append(("health", (user_id, ticker_context_service, quote_service)))
        if self.health_fails:
            raise RuntimeError("boom")
        return [_snap("HPG", "AT_RISK"), _snap("VNM", "REVIEW_DUE"), _snap("FPT", "OK")]

    async def active_theses(self, session: Any, user_id: str | None) -> list[_Brief]:
        return [
            _Brief("HPG", ThesisDirection.BULLISH, "Thép hồi phục " + "y" * 150),
            _Brief("VNM", None, None),
        ]

    async def recent_lesson_texts(self, session: Any, user_id: str, *, limit: int) -> list[str]:
        self.calls.append(("lessons", limit))
        return ["Cắt lỗ sớm " + "x" * 200, "", "Đừng FOMO"]

    async def exit_pattern_block(self, session: Any, user_id: str) -> str:
        return "Exit patterns (last 10 trades):\n  - early_exit: 4 lần (40%)"

    async def behavioral_dna_block(self, session: Any, user_id: str) -> str:
        return "Win rate: 55% (n=20)"

    async def count_active_theses(self, session: Any, user_id: str) -> int:
        return self.active_count

    async def recent_decisions(self, session: Any, user_id: str, *, limit: int) -> list[_Decision]:
        self.calls.append(("decisions", limit))
        return self.decisions


@dataclass
class FakePortfolioSource:
    exposures: list[_Exposure] = field(default_factory=list)

    async def portfolio_context(self, session: Any, user_id: str) -> PortfolioContext:
        positions = [
            PositionSummary(
                ticker="HPG",
                qty=1000.0,
                avg_cost=28000.0,
                sector="Materials",
                thesis_id=None,
                locked_qty=200.0,
                locked_reason="ESOP",
                locked_until=date(2027, 1, 1),
            ),
            PositionSummary(
                ticker="VCB", qty=500.0, avg_cost=87500.0, sector="Banking", thesis_id=1
            ),
        ]
        return PortfolioContext(
            user_id=user_id,
            open_positions=positions,
            sector_weights={"Banking": 61.0, "Materials": 39.0},
            total_realized_pnl=3200000.0,
            position_count=2,
        )

    async def open_position_exposures(self, session: Any, user_id: str) -> list[_Exposure]:
        return self.exposures


_PROFILE_PART = (
    "[Investor profile]\n"
    "  Khẩu vị rủi ro: medium\n"
    "  Trading style: fundamental | swing\n"
    "  Ngành ưu tiên: Banking, Tech\n"
    "  Tránh: penny\n"
    "  Ghi chú: Win rate 30d: 60% | Avg hold: 12d"
)
_SNAP_TAIL = (
    '" — health=0.30, review=9d trước, stop_loss=25,000 (còn 4.2%), '
    "giả định: 2/3 còn valid, verdict: WEAKENING"
)
_HEALTH_PART = (
    "[Thesis health]\n"
    "Thesis health (3 active):\n"
    f'  [HPG | BULLISH | AT_RISK] "HPG thesis{_SNAP_TAIL}\n'
    f'  [VNM | BULLISH | REVIEW_DUE] "VNM thesis{_SNAP_TAIL}\n'
    f'  [FPT | BULLISH | OK] "FPT thesis{_SNAP_TAIL}\n'
    "  ⚠️  AT_RISK/INVALIDATED: HPG — xem xét ngay, có thể cần action.\n"
    "  🔔 Cần review: VNM"
)
_FALLBACK_PART = (
    "[Thesis health]\nActive theses:\n  - HPG (BULLISH): Thép hồi phục " + "y" * 106 + "\n  - VNM"
)
_REST = (
    "[Recent lessons:\n"
    "  - Cắt lỗ sớm " + "x" * 139 + "\n"
    "  - Đừng FOMO]\n\n"
    "[Portfolio hiện tại]\n"
    "Portfolio (2 vị thế mở):\n"
    "  - HPG: 1,000 cp @ 28,000 [Materials] | KHÔNG BÁN ĐƯỢC 200 cp (ESOP)"
    " — mở khóa 2027-01-01; chỉ bán được 800 cp\n"
    "  - VCB: 500 cp @ 87,500 [Banking]\n"
    "  Tỷ trọng ngành: Banking: 61.0%, Materials: 39.0%\n"
    "  Realized P&L: +3,200,000\n\n"
    "Sector context:\n"
    "  Materials: giá thép, HRC\n"
    "  Banking: NIM, CASA\n\n"
    "[Behavioral DNA]\n"
    "Win rate: 55% (n=20)\n\n"
    "[Exit pattern warnings]\n"
    "Exit patterns (last 10 trades):\n"
    "  - early_exit: 4 lần (40%)"
)
EXPECTED = "\n\n".join([_PROFILE_PART, _HEALTH_PART, _REST])
EXPECTED_FALLBACK = "\n\n".join([_PROFILE_PART, _FALLBACK_PART, _REST])


@pytest.fixture
def _isolate_non_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the non-domain inputs (profile settings, registry, memory, price sources)."""
    from src.market.registry import registry

    async def _profile(self: Any, user_id: str | None = None) -> dict[str, Any]:
        return {
            "risk_appetite": "medium",
            "avoid_list": ["penny"],
            "preferred_sectors": ["Banking", "Tech"],
            "trading_style": "fundamental | swing",
            "notes": "Win rate 30d: 60% | Avg hold: 12d",
        }

    async def _no_memory(self: Any, user_id: str | None) -> tuple[str, str]:
        return "", ""

    sector_ctx = {"HPG": "Materials: giá thép, HRC", "VCB": "Banking: NIM, CASA"}
    monkeypatch.setattr(InvestorProfileService, "get_profile", _profile)
    monkeypatch.setattr(ContextBuilder, "_fetch_memory_context", _no_memory)
    monkeypatch.setattr(registry, "get_sector_context_str", sector_ctx.__getitem__)
    monkeypatch.setattr(mod, "_resolve_price_sources", lambda: ("TCS", "QS"))


def _sources(thesis: FakeThesisSource | None = None) -> DomainContextSources:
    return DomainContextSources(
        thesis=thesis or FakeThesisSource(), portfolio=FakePortfolioSource()
    )


@pytest.mark.usefixtures("_isolate_non_domain")
async def test_build_with_fake_sources_matches_pre_refactor_snapshot() -> None:
    thesis = FakeThesisSource()
    session = _FakeSession()

    ctx = await ContextBuilder(session, sources=_sources(thesis)).build(user_id=USER)  # type: ignore[arg-type]

    assert render_for_agent(ctx) == EXPECTED
    assert session.savepoints == 7  # one SAVEPOINT per sub-fetch, as before
    assert ("health", (USER, "TCS", "QS")) in thesis.calls
    assert ("lessons", 3) in thesis.calls


@pytest.mark.usefixtures("_isolate_non_domain")
async def test_thesis_health_failure_falls_back_to_flat_summary() -> None:
    sources = _sources(FakeThesisSource(health_fails=True))

    ctx = await ContextBuilder(_FakeSession(), sources=sources).build(user_id=USER)  # type: ignore[arg-type]

    assert render_for_agent(ctx) == EXPECTED_FALLBACK


@pytest.mark.usefixtures("_isolate_non_domain")
async def test_unresolvable_sources_degrade_to_empty_domain_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mod, "resolve_domain_sources", lambda: None)

    ctx = await ContextBuilder(_FakeSession()).build(user_id=USER)  # type: ignore[arg-type]

    assert render_for_agent(ctx) == _PROFILE_PART


def test_default_sources_come_from_bootstrap_wiring() -> None:
    from src.platform.bootstrap import get_ai_context_sources
    from src.portfolio.ai_context import PortfolioAIContextSource
    from src.thesis.ai_context import ThesisAIContextSource

    sources = get_ai_context_sources()

    assert isinstance(sources, DomainContextSources)
    assert isinstance(sources.thesis, ThesisAIContextSource)
    assert isinstance(sources.portfolio, PortfolioAIContextSource)
    assert isinstance(ContextBuilder(_FakeSession())._sources, DomainContextSources)  # type: ignore[arg-type]


async def test_investor_profile_snapshot_from_fake_sources(session: Any) -> None:
    now = datetime.datetime.now(datetime.UTC)
    decisions = [
        _Decision("giữ kỷ luật", "early_exit", now - datetime.timedelta(days=3), now, True, True),
        _Decision(None, "early_exit", now - datetime.timedelta(days=4), now, True, False),
        _Decision("", None, now - datetime.timedelta(days=40), None, False, False),
    ]
    thesis = FakeThesisSource(decisions=decisions, active_count=2)
    portfolio = FakePortfolioSource(
        exposures=[_Exposure("Banking", 100, 90_000), _Exposure(None, 100, 10_000)]
    )
    svc = InvestorProfileService(
        session, sources=DomainContextSources(thesis=thesis, portfolio=portfolio)
    )

    snap = await svc.build_snapshot(user_id=USER)

    assert ("decisions", 50) in thesis.calls
    assert snap.active_thesis_count == 2
    assert snap.win_rate_30d == 50.0
    assert snap.avg_hold_days == 3.5
    assert snap.portfolio_bias == "Banking 90%, Unknown 10%"
    assert _parse_json_list(snap.top_lessons) == ["giữ kỷ luật"]
    assert _parse_json_list(snap.behavioral_patterns) == ["early_exit"]
