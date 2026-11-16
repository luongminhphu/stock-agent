"""A-23 — structured footer refs drive reaction side effects; no ticker guessing."""

from __future__ import annotations

import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from src.bot import signal_reaction_listener as srl
from src.bot.commands.proactive_watch_embeds import build_proactive_watch_embed
from src.bot.commands.watchlist_embeds import build_scan_embed
from src.bot.embed_refs import EmbedRefs, format_refs, parse_refs, refs_from_message

NOW = datetime.datetime(2026, 11, 16, 3, 0, tzinfo=datetime.UTC)


def test_format_and_parse_round_trip() -> None:
    text = "Triggered lúc 10:00 ICT · stock-agent · " + format_refs(ticker="hpg", alert_id=42)
    assert parse_refs(text) == EmbedRefs(ticker="HPG", alert_id=42)
    assert parse_refs("Scan lúc 10:00 ICT — 3 tín hiệu") == EmbedRefs()
    assert format_refs() == ""


def test_proactive_watch_embed_carries_refs() -> None:
    embed = build_proactive_watch_embed(
        ticker="vic",
        condition="PRICE_BREAKOUT",
        priority=2,
        details="d",
        triggered_at=NOW,
        alert_id=7,
    )
    assert refs_from_message(SimpleNamespace(embeds=[embed])) == EmbedRefs("VIC", 7)


def _signal(ticker: str, alert_ids: list[int]) -> SimpleNamespace:
    return SimpleNamespace(
        ticker=ticker,
        change_pct=3.0,
        has_alerts=bool(alert_ids),
        description="x",
        triggered_alerts=[SimpleNamespace(id=i) for i in alert_ids],
    )


def test_scan_embed_refs_only_when_unambiguous() -> None:
    one = build_scan_embed(SimpleNamespace(signals=[_signal("FPT", [9])]), NOW)
    many = build_scan_embed(SimpleNamespace(signals=[_signal("FPT", [9]), _signal("HPG", [])]), NOW)
    assert refs_from_message(SimpleNamespace(embeds=[one])) == EmbedRefs("FPT", 9)
    assert refs_from_message(SimpleNamespace(embeds=[many])) == EmbedRefs()


def _event(emoji: str) -> MagicMock:
    ev = MagicMock(spec=discord.RawReactionActionEvent)
    ev.user_id, ev.channel_id, ev.message_id = 1, 2, 333
    ev.emoji = emoji
    return ev


def _listener(message: object) -> srl.SignalReactionListener:
    bot = MagicMock()
    bot.user.id = 99
    channel = MagicMock()
    channel.fetch_message = AsyncMock(return_value=message)
    bot.get_channel.return_value = channel
    return srl.SignalReactionListener(bot)


@pytest.fixture
def spies(monkeypatch: pytest.MonkeyPatch) -> dict[str, AsyncMock]:
    monkeypatch.setattr(srl, "is_owner", lambda _uid: True)
    out = {
        "memory": AsyncMock(return_value=True),
        "alert": AsyncMock(),
        "thesis": AsyncMock(),
        "ignore": AsyncMock(),
    }
    monkeypatch.setattr(srl.MemoryService, "log_user_signal", out["memory"])
    monkeypatch.setattr(srl, "_record_alert_reaction", out["alert"])
    monkeypatch.setattr(srl, "_forward_execution_to_thesis", out["thesis"])
    monkeypatch.setattr(srl, "_emit_ignore_alert_action", out["ignore"])
    return out


async def test_reaction_uses_footer_refs(spies: dict[str, AsyncMock]) -> None:
    embed = discord.Embed(title="AI nói về HPG và FPT")
    embed.set_footer(text="stock-agent · ticker:FPT · alert:5")
    message = SimpleNamespace(author=SimpleNamespace(id=99), embeds=[embed], content="VNM")

    await _listener(message)._handle(_event("✅"))

    spies["thesis"].assert_awaited_once()
    assert spies["thesis"].await_args.kwargs["ticker"] == "FPT"
    spies["alert"].assert_awaited_once_with(user_id="1", alert_id=5, signal="bought")


async def test_reaction_without_refs_records_no_decision(spies: dict[str, AsyncMock]) -> None:
    embed = discord.Embed(title="HPG bứt phá")  # free text only: no guessing
    message = SimpleNamespace(author=SimpleNamespace(id=99), embeds=[embed], content="HPG")

    await _listener(message)._handle(_event("✅"))

    spies["memory"].assert_awaited_once()
    assert spies["memory"].await_args.kwargs["ticker"] is None
    spies["thesis"].assert_not_awaited()
    spies["alert"].assert_not_awaited()
