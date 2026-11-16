"""ContextBuilder — assembles investor context for AI agent calls.

Owner: ai segment.
Callers: ai/agents/*.py only.

Builds an InvestorContext from:
  - ai.memory.investor_profile (static profile + risk settings)
  - thesis segment via ThesisContextSource (health snapshots, lessons,
    exit patterns, behavioral DNA)
  - portfolio segment via PortfolioContextSource (portfolio bias)
  - market.registry (sector key_metrics per position ticker)  ← V2-3
  - ai.memory (MemoryContext — episodic + semantic memory)    ← V2
  - ai.memory (PatternSynthesisOutput — synthesized patterns) ← Wave 8

Boundary rule (contract ``ai-no-domain``):
  ContextBuilder does NOT import thesis/portfolio. Domain data arrives through the
  ``DomainContextSources`` ports (``src/ai/context_ports.py``), implemented by the
  owning segments and wired by ``platform.bootstrap``. Pass ``sources=`` explicitly
  (tests, custom wiring) or let the constructor resolve the bootstrap default.
  Prompt formatting stays here; sources return plain data and never write.

Backward compatibility:
  ContextBuilder(session) still works exactly as before.
  memory injection is additive — if MemoryService fails, context is still built.
  pattern synthesis is additive — if synthesis fails, context is still built.
  sector context injection is additive — if registry fails, context is still built.
  thesis health injection replaces the old flat summary — same slot in
  InvestorContext.active_thesis_summary; zero signature change for agents.
  replay_pattern_block is additive — if LessonService fails, context is
  still built (empty string, block skipped in render_for_agent).

Wave 3 fix:
  _fetch_investor_profile() now calls svc.get_profile(user_id=user_id) which
  exists on InvestorProfileService. Previously called svc.get_profile() on a
  method that did not exist → always raised AttributeError → profile block
  was always empty despite data being available in DB.

V3 (ThesisHealthSnapshot):
  _fetch_thesis_summary() replaced by _fetch_thesis_health().
  Produces urgency-sorted, stop-loss-proximity-aware block instead of a
  flat text dump. Falls back to old summary method if import fails.

Wave 8 (PatternSynthesisOutput injection):
  _fetch_memory_context() now returns tuple(episodic_block, pattern_block).
  pattern_block comes from MemoryConsolidator.synthesize_patterns() when
  the latest snapshot is stale (> PATTERN_STALE_DAYS=3 days) or missing.
  Two separate InvestorContext slots:
    memory_context_block      ← existing episodic + snapshot render
    pattern_synthesis_block   ← new synthesized patterns + bias_warnings
  render_for_agent() renders both blocks; pattern block auto-skips when
  PatternSynthesisOutput.confidence < 0.5 (handled inside to_prompt_block()).

Wave 9 (ReplayAgent exit pattern injection):
  _fetch_replay_pattern(user_id) → LessonService.get_pattern_summary()
  Returns a structured exit pattern warning block surfaced in AI context.
  replay_pattern_block slot added to InvestorContext.
  Rendered as [Exit pattern warnings] in render_for_agent().
  Additive — silently skipped when LessonService not available or no data.

Session safety:
  build() runs each _fetch_* inside session.begin_nested() (SAVEPOINT).
  A DB-level failure in any fetch aborts only that savepoint — the outer
  session stays healthy. This prevents "current transaction is aborted"
  cascade on downstream SELECTs and INSERTs.
  asyncio.gather() was intentionally removed: concurrent execution on a
  shared AsyncSession is not safe when one coroutine can abort the PG
  transaction mid-flight.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from src.ai.context_ports import DomainContextSources, require_sources, resolve_domain_sources
from src.platform.logging import get_logger

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

# Synthesize fresh patterns when the latest snapshot is older than this.
_PATTERN_STALE_DAYS = 3

# Wave D.2: cooldown guard is now DB-backed via memory_snapshots.last_synthesis_at.
# The volatile _SYNTHESIS_COOLDOWN_TS dict has been replaced — cooldown survives restarts.
_SYNTHESIS_COOLDOWN_MINUTES = 60  # kept as named constant for clarity


@dataclass
class InvestorContext:
    """Assembled investor context — passed to render_for_agent()."""

    # From ai.memory.investor_profile
    risk_appetite: str = ""
    avoid_list: list[str] = field(default_factory=list)
    preferred_sectors: list[str] = field(default_factory=list)
    trading_style: str = ""
    notes: str = ""

    # From thesis segment (V3: ThesisHealthSnapshot formatted block)
    active_thesis_summary: str = ""

    # From thesis.lesson_service
    recent_lessons: str = ""

    # From portfolio segment + market.registry (V2-3)
    portfolio_bias: str = ""

    # From ai.memory — episodic + snapshot render (V2, unchanged)
    memory_context_block: str = ""

    # From ai.memory — synthesized patterns + bias_warnings (Wave 8)
    pattern_synthesis_block: str = ""

    # From ai.agents.replay via LessonService — exit pattern warnings (Wave 9)
    replay_pattern_block: str = ""

    # From thesis.behavioral_dna_service — aggregated DecisionLog profile (Wave 3)
    behavioral_dna_block: str = ""


def _resolve_price_sources() -> tuple[object | None, object | None]:
    """Nguồn giá cho thesis health (Wave D4c): TickerContext + quote fallback.

    Lazy import bootstrap (tránh vòng import); chưa bootstrap (unit test) → (None, None)
    → health_snapshot bỏ qua giá, không bật AT_RISK theo stop.
    """
    try:
        from src.platform.bootstrap import get_quote_service, get_ticker_context_service
    except Exception:  # pragma: no cover — import lỗi coi như không có nguồn giá
        return None, None
    ticker_ctx = quote_svc = None
    with contextlib.suppress(RuntimeError):
        ticker_ctx = get_ticker_context_service()
    with contextlib.suppress(RuntimeError):
        quote_svc = get_quote_service()
    return ticker_ctx, quote_svc


class ContextBuilder:
    """Assembles InvestorContext by querying domain segment read-APIs.

    Usage::

        ctx = await ContextBuilder(session).build(user_id="user_001")
        profile_str = render_for_agent(ctx)

    ``sources`` defaults to the bootstrap-wired ``DomainContextSources``; when none can be
    resolved every domain fetch degrades to an empty block (logged), as on any failure.
    """

    def __init__(
        self,
        session: AsyncSession,
        sources: DomainContextSources | None = None,
    ) -> None:
        self._session = session
        self._sources = sources if sources is not None else resolve_domain_sources()

    async def build(self, user_id: str | None = None) -> InvestorContext:
        """Fetch all context layers sequentially, each in an isolated SAVEPOINT.

        Each sub-fetch runs inside session.begin_nested() so that a DB-level
        failure (constraint violation, schema mismatch, etc.) rolls back only
        that savepoint — the outer session stays healthy for all subsequent
        queries in the same request.

        Note: asyncio.gather() was intentionally removed. Running multiple
        coroutines concurrently on a shared AsyncSession is unsafe when any
        one of them can abort the PostgreSQL transaction mid-flight, causing
        all later queries to fail with "current transaction is aborted".
        """
        ctx = InvestorContext()
        fetch_apply_pairs = [
            (self._fetch_investor_profile, _apply_profile),
            (self._fetch_thesis_health, _apply_thesis),
            (self._fetch_recent_lessons, _apply_lessons),
            (self._fetch_portfolio_bias, _apply_portfolio),
            (self._fetch_memory_context, _apply_memory),
            (self._fetch_replay_pattern, _apply_replay_pattern),  # Wave 9
            (self._fetch_behavioral_dna, _apply_behavioral_dna),  # Wave 3
        ]
        for fetch_fn, apply_fn in fetch_apply_pairs:
            try:
                async with self._session.begin_nested():
                    result = await fetch_fn(user_id)
                apply_fn(ctx, result)
            except Exception as exc:
                logger.warning(
                    "context_builder.fetch_isolated_failed",
                    fn=fetch_fn.__name__,
                    error=str(exc),
                )
        return ctx

    # ------------------------------------------------------------------
    # Private fetch methods — each returns a plain value or raises
    # ------------------------------------------------------------------

    async def _fetch_investor_profile(self, user_id: str | None) -> dict[str, Any]:
        """Fetch investor profile dict from InvestorProfileService.

        Wave 3: calls svc.get_profile(user_id=user_id) — the correct
        public method that returns a ContextBuilder-compatible dict.
        """
        try:
            from src.ai.memory.investor_profile import InvestorProfileService

            svc = InvestorProfileService(self._session, sources=self._sources)
            profile = await svc.get_profile(user_id=user_id)
            return profile if isinstance(profile, dict) else {}
        except Exception as exc:
            logger.warning("context_builder.investor_profile_failed", error=str(exc))
            return {}

    async def _fetch_thesis_health(self, user_id: str | None) -> str:
        """Build thesis context using ThesisHealthSnapshot (V3).

        Returns urgency-sorted, stop-loss-proximity-aware thesis block.
        Falls back to flat summary if ThesisHealthSnapshot is unavailable.
        Never raises — thesis failure must not block AI calls.
        """
        if not user_id:
            return ""
        try:
            thesis_src = require_sources(self._sources).thesis
            ticker_ctx, quote_svc = _resolve_price_sources()
            snapshots = await thesis_src.health_snapshots(
                self._session,
                user_id,
                ticker_context_service=ticker_ctx,
                quote_service=quote_svc,
            )
            if not snapshots:
                return ""

            lines = [f"Thesis health ({len(snapshots)} active):"]
            for snap in snapshots:
                lines.append(f"  {snap.format_for_prompt()}")

            # Urgency summary line — draw agent's attention to AT_RISK
            at_risk = [s for s in snapshots if s.urgency_flag in ("AT_RISK", "INVALIDATED")]
            review_due = [s for s in snapshots if s.urgency_flag == "REVIEW_DUE"]
            if at_risk:
                tickers = ", ".join(s.ticker for s in at_risk)
                lines.append(
                    f"  \u26a0\ufe0f  AT_RISK/INVALIDATED: {tickers} — "
                    f"xem x\u00e9t ngay, c\u00f3 th\u1ec3 c\u1ea7n action."
                )
            if review_due:
                tickers = ", ".join(s.ticker for s in review_due)
                lines.append(f"  \U0001f514 C\u1ea7n review: {tickers}")

            return "\n".join(lines)

        except Exception as exc:
            logger.warning(
                "context_builder.thesis_health_failed",
                user_id=user_id,
                error=str(exc),
            )
            # Fallback to old flat summary on import/runtime error
            return await self._fetch_thesis_summary_fallback(user_id)

    async def _fetch_thesis_summary_fallback(self, user_id: str | None) -> str:
        """Legacy flat thesis summary — used as fallback only."""
        try:
            thesis_src = require_sources(self._sources).thesis
            theses = await thesis_src.active_theses(self._session, user_id)
            if not theses:
                return ""
            lines = []
            for t in theses[:5]:
                ticker = t.ticker
                direction = t.direction
                summary = t.summary or ""
                line = f"  - {ticker}"
                if direction:
                    line += f" ({direction})"
                if summary:
                    line += f": {summary[:120]}"
                lines.append(line)
            return "Active theses:\n" + "\n".join(lines)
        except Exception as exc:
            logger.warning("context_builder.thesis_summary_fallback_failed", error=str(exc))
            return ""

    async def _fetch_recent_lessons(self, user_id: str | None) -> str:
        if not user_id:
            return ""
        try:
            thesis_src = require_sources(self._sources).thesis
            lessons = await thesis_src.recent_lesson_texts(self._session, user_id, limit=3)
            if not lessons:
                return ""
            lines = []
            for text in lessons:
                if text:
                    lines.append(f"  - {text[:150]}")
            if not lines:
                return ""
            return "Recent lessons:\n" + "\n".join(lines)
        except Exception as exc:
            logger.warning("context_builder.recent_lessons_failed", error=str(exc))
            return ""

    async def _fetch_portfolio_bias(self, user_id: str | None) -> str:
        """Build portfolio bias string with P&L details + sector key_metrics.

        V2-3 changes:
          - Uses port_ctx.format_for_prompt() instead of str(port_ctx)
            to avoid raw dataclass repr leaking into AI prompts.
          - Injects sector key_metrics from market.registry per ticker
            (deduped by sector string, capped at 5 distinct sectors).
        """
        if not user_id:
            return ""
        try:
            from src.market.registry import registry

            portfolio_src = require_sources(self._sources).portfolio
            port_ctx = await portfolio_src.portfolio_context(self._session, user_id)
            if not port_ctx.has_positions:
                return ""

            base = port_ctx.format_for_prompt()

            # Inject sector key_metrics from market/registry (V2-1)
            sector_blocks: list[str] = []
            seen_contexts: set[str] = set()
            for pos in port_ctx.open_positions:
                ctx_str = registry.get_sector_context_str(pos.ticker)
                if ctx_str and ctx_str not in seen_contexts:
                    seen_contexts.add(ctx_str)
                    sector_blocks.append(ctx_str)
                    if len(sector_blocks) >= 5:  # cap to avoid prompt bloat
                        break

            if sector_blocks:
                base += "\n\nSector context:\n" + "\n".join(f"  {s}" for s in sector_blocks)

            return base
        except Exception as exc:
            logger.warning("context_builder.portfolio_bias_failed", error=str(exc))
            return ""

    async def _fetch_memory_context(self, user_id: str | None) -> tuple[str, str]:
        """Fetch episodic memory block AND synthesize patterns (Wave 8).

        Returns:
            tuple(episodic_block, pattern_block)

            episodic_block: existing MemoryService.get_memory_context() render —
                            unchanged from V2 output.
            pattern_block:  PatternSynthesisOutput.to_prompt_block() — non-empty
                            only when confidence >= 0.5 and synthesis succeeds.
                            Empty string if synthesis is skipped or fails.

        Synthesis is triggered when:
          - user_id is set, AND
          - latest MemorySnapshot is missing or older than _PATTERN_STALE_DAYS (3)

        Both legs are individually guarded: episodic failure does not abort
        synthesis and vice versa. Neither raises.
        """
        if not user_id:
            return "", ""

        episodic_block = ""
        pattern_block = ""

        # --- Leg 1: episodic + snapshot render (unchanged from V2) ---
        try:
            from src.ai.memory.memory_service import MemoryService

            mem_ctx = await MemoryService.get_memory_context(self._session, user_id=user_id)
            if not mem_ctx.is_empty():
                episodic_block = mem_ctx.render()
        except Exception as exc:
            logger.warning(
                "context_builder.memory_episodic_failed",
                user_id=user_id,
                error=str(exc),
            )

        # --- Leg 2: pattern synthesis (Wave 8) ---
        try:
            from src.ai.memory.consolidator import MemoryConsolidator
            from src.ai.memory.repository import MemorySnapshotRepository
            from src.platform.bootstrap import get_ai_client

            # Check snapshot freshness — only synthesize when stale or missing
            snapshot_repo = MemorySnapshotRepository(self._session)
            latest = await snapshot_repo.get_latest(user_id=user_id)
            stale_threshold = datetime.now(tz=UTC) - timedelta(days=_PATTERN_STALE_DAYS)

            is_stale = (
                latest is None
                or getattr(latest, "period_end", None) is None
                or latest.period_end < stale_threshold
            )

            if is_stale:
                # Wave D.2: DB-backed cooldown guard — survives restarts.
                # Read last_synthesis_at from the latest memory_snapshots row.
                # If synthesis ran within _SYNTHESIS_COOLDOWN_MINUTES: skip + render
                # from stored snapshot. Otherwise: synthesize + stamp the column.
                now_utc = datetime.now(tz=UTC)
                last_synth_db: datetime | None = getattr(latest, "last_synthesis_at", None)

                within_cooldown = (
                    last_synth_db is not None
                    and (now_utc - last_synth_db).total_seconds() < _SYNTHESIS_COOLDOWN_MINUTES * 60
                )

                if within_cooldown:
                    logger.info(
                        "context_builder.pattern_synthesis.cooldown_skip",
                        user_id=user_id,
                        last_synthesis_at=str(last_synth_db),
                    )
                    # Render from stored behavioral_patterns blob instead of synthesizing
                    behavioral = getattr(latest, "behavioral_patterns", None) if latest else None
                    if behavioral:
                        try:
                            import json

                            from src.ai.memory.consolidator import PatternSynthesisOutput

                            stored = json.loads(behavioral)
                            synth = PatternSynthesisOutput(**stored)
                            pattern_block = synth.to_prompt_block()
                        except Exception:
                            pass  # Malformed stored blob — skip silently
                else:
                    logger.info(
                        "context_builder.pattern_synthesis.trigger",
                        user_id=user_id,
                        latest_snapshot_end=str(getattr(latest, "period_end", None)),
                    )
                    # Dung singleton da bootstrap (co api_key); AIClient() tran se TypeError.
                    ai_client = get_ai_client()
                    consolidator = MemoryConsolidator(client=ai_client, user_id=user_id)
                    output = await consolidator.synthesize_patterns(self._session)
                    if output is not None:
                        pattern_block = output.to_prompt_block()
                        # to_prompt_block() returns "" when confidence < 0.5 — no extra guard

                        # Wave D.2: stamp last_synthesis_at on the latest snapshot row.
                        # Uses UPDATE directly — avoids re-fetching or re-inserting the snapshot.
                        if latest is not None:
                            try:
                                from sqlalchemy import update as _update

                                from src.ai.memory.models import MemorySnapshot as _MS

                                await self._session.execute(
                                    _update(_MS)
                                    .where(_MS.id == latest.id)
                                    .values(last_synthesis_at=now_utc)
                                )
                                # No commit here — caller owns the outer transaction.
                                # SAVEPOINT context in build() will flush this UPDATE
                                # before the outer session commits.
                            except Exception as stamp_exc:
                                logger.warning(
                                    "context_builder.pattern_synthesis.stamp_failed",
                                    user_id=user_id,
                                    error=str(stamp_exc),
                                )
            else:
                # Snapshot is fresh — render pattern block from stored JSON blob
                behavioral = getattr(latest, "behavioral_patterns", None)
                if behavioral:
                    try:
                        import json

                        from src.ai.memory.consolidator import PatternSynthesisOutput

                        stored = json.loads(behavioral)
                        synth = PatternSynthesisOutput(**stored)
                        pattern_block = synth.to_prompt_block()
                    except Exception:
                        pass  # Malformed stored blob — skip silently

        except Exception as exc:
            logger.warning(
                "context_builder.pattern_synthesis_failed",
                user_id=user_id,
                error=str(exc),
            )

        return episodic_block, pattern_block

    async def _fetch_replay_pattern(self, user_id: str | None) -> str:
        """Fetch exit pattern summary from LessonService (Wave 9).

        Calls LessonService.get_pattern_summary() which aggregates
        ReplayOutcomeRecord data written by ReplayAgent post-SELL.

        Returns a formatted warning block when pattern data exists,
        empty string otherwise. Never raises.

        Format example (rendered by LessonService.get_pattern_summary):

            Exit patterns (last 30 trades):
              - early_exit: 8 lần (40%) — hay thoát trước khi thesis hoàn thành
              - stop_loss_ignored: 3 lần (15%) — cần kỷ luật hơn
            ⚠ Bias cảnh báo: bạn có xu hướng thoát sớm khi thị trường biến động.
        """
        if not user_id:
            return ""
        try:
            thesis_src = require_sources(self._sources).thesis
            return await thesis_src.exit_pattern_block(self._session, user_id)
        except Exception as exc:
            logger.warning(
                "context_builder.replay_pattern_failed",
                user_id=user_id,
                error=str(exc),
            )
            return ""

    async def _fetch_behavioral_dna(self, user_id: str | None) -> str:
        """Fetch Behavioral DNA prompt block from thesis segment (Wave 3).

        BehavioralDNAService aggregates DecisionLog history (win rates, hold
        duration, exit discipline, recurring patterns) into a compact block
        for prompt injection. Returns "" when fewer than _MIN_SAMPLE_SIZE
        evaluated decisions exist — agents simply run without DNA context.

        Owner of the data: thesis segment. This fetch is a read-only
        consumer call; no domain logic lives here.
        """
        if not user_id:
            return ""
        try:
            thesis_src = require_sources(self._sources).thesis
            return await thesis_src.behavioral_dna_block(self._session, user_id)
        except Exception as exc:
            logger.warning(
                "context_builder.behavioral_dna_failed",
                user_id=user_id,
                error=str(exc),
            )
            return ""


# ---------------------------------------------------------------------------
# Apply helpers — each applies one result slot into InvestorContext
# ---------------------------------------------------------------------------


def _apply_profile(ctx: InvestorContext, result: object) -> None:
    if isinstance(result, dict) and result:
        ctx.risk_appetite = result.get("risk_appetite", "")
        ctx.avoid_list = result.get("avoid_list", [])
        ctx.preferred_sectors = result.get("preferred_sectors", [])
        ctx.trading_style = result.get("trading_style", "")
        ctx.notes = result.get("notes", "")


def _apply_thesis(ctx: InvestorContext, result: object) -> None:
    if isinstance(result, str):
        ctx.active_thesis_summary = result


def _apply_lessons(ctx: InvestorContext, result: object) -> None:
    if isinstance(result, str):
        ctx.recent_lessons = result


def _apply_portfolio(ctx: InvestorContext, result: object) -> None:
    if isinstance(result, str):
        ctx.portfolio_bias = result


def _apply_memory(ctx: InvestorContext, result: object) -> None:
    """Unpack tuple(episodic_block, pattern_block) into two ctx slots.

    Wave 8: _fetch_memory_context() now returns a tuple instead of str.
    _apply_memory() handles both the new tuple and the legacy str shape
    for safety — in case a test or stub returns a plain string.
    """
    if isinstance(result, tuple) and len(result) == 2:
        episodic_block, pattern_block = result
        if isinstance(episodic_block, str):
            ctx.memory_context_block = episodic_block
        if isinstance(pattern_block, str):
            ctx.pattern_synthesis_block = pattern_block
    elif isinstance(result, str):
        # Legacy fallback — plain string from old _fetch_memory_context()
        ctx.memory_context_block = result


def _apply_replay_pattern(ctx: InvestorContext, result: object) -> None:
    """Apply replay exit pattern block into InvestorContext (Wave 9)."""
    if isinstance(result, str) and result:
        ctx.replay_pattern_block = result


def _apply_behavioral_dna(ctx: InvestorContext, result: object) -> None:
    """Apply Behavioral DNA block into InvestorContext (Wave 3)."""
    if isinstance(result, str) and result:
        ctx.behavioral_dna_block = result


# ---------------------------------------------------------------------------
# render_for_agent — formats InvestorContext for prompt injection
# ---------------------------------------------------------------------------


def render_for_agent(ctx: InvestorContext) -> str:
    """Render InvestorContext into a structured prompt block.

    Called by agents just before constructing their system prompt.
    Returns empty string if context is fully empty (no-op for agents).

    Wave 8: renders [Investor patterns] block after [Memory context]
    when pattern_synthesis_block is non-empty. The block is pre-guarded
    by PatternSynthesisOutput.to_prompt_block() (confidence < 0.5 → "").

    Wave 9: renders [Exit pattern warnings] block at the end when
    replay_pattern_block is non-empty — positioned last so it is the
    freshest signal an agent reads before generating a verdict.
    """
    parts: list[str] = []

    # Investor profile
    profile_lines: list[str] = []
    if ctx.risk_appetite:
        profile_lines.append(f"  Kh\u1ea9u v\u1ecb r\u1ee7i ro: {ctx.risk_appetite}")
    if ctx.trading_style:
        profile_lines.append(f"  Trading style: {ctx.trading_style}")
    if ctx.preferred_sectors:
        profile_lines.append(f"  Ng\u00e0nh \u01b0u ti\u00ean: {', '.join(ctx.preferred_sectors)}")
    if ctx.avoid_list:
        profile_lines.append(f"  Tr\u00e1nh: {', '.join(ctx.avoid_list)}")
    if ctx.notes:
        profile_lines.append(f"  Ghi ch\u00fa: {ctx.notes}")
    if profile_lines:
        parts.append("[Investor profile]\n" + "\n".join(profile_lines))

    # Active theses (V3: ThesisHealthSnapshot block)
    if ctx.active_thesis_summary:
        parts.append(f"[Thesis health]\n{ctx.active_thesis_summary}")

    # Recent lessons
    if ctx.recent_lessons:
        parts.append(f"[{ctx.recent_lessons}]")

    # Portfolio — V2-3: formatted with sector context injected
    if ctx.portfolio_bias:
        parts.append(f"[Portfolio hi\u1ec7n t\u1ea1i]\n{ctx.portfolio_bias}")

    # Memory — episodic + snapshot render (V2, unchanged)
    if ctx.memory_context_block:
        parts.append(ctx.memory_context_block)

    # Patterns — synthesized patterns + bias_warnings (Wave 8)
    if ctx.pattern_synthesis_block:
        parts.append(ctx.pattern_synthesis_block)

    # Behavioral DNA — aggregated DecisionLog profile (Wave 3).
    # Before exit-pattern warnings: long-window stats first, recent exits after.
    if ctx.behavioral_dna_block:
        parts.append(f"[Behavioral DNA]\n{ctx.behavioral_dna_block}")

    # Exit pattern warnings — from ReplayAgent post-trade feedback (Wave 9)
    # Positioned last: freshest behavioral signal, read immediately before verdict.
    if ctx.replay_pattern_block:
        parts.append(f"[Exit pattern warnings]\n{ctx.replay_pattern_block}")

    return "\n\n".join(parts)
