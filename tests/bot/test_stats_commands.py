"""Statistics slash commands: input -> StatsService call -> embed (fake service, no Discord)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands
from discord.ext import commands

from src.bot.access import OwnerOnlyTree
from src.bot.commands.stats import CONDITION_PRESETS, StatsCog, normalize_ticker
from src.bot.commands.stats_embeds import FOOTER, UNAVAILABLE_PREFIX
from src.platform.config import settings
from src.stats.common import Unavailable
from src.stats.conditions import Always, DrawdownFromHigh
from src.stats.language import find_forbidden
from tests.bot.fakes_glossary import FakeGlossary

STATS_COMMANDS = {
    "baserate",
    "drawdown",
    "valuation",
    "volregime",
    "liquidity",
    "event",
    "seasonality",
    "breadth",
}


class _Report:
    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.horizon: int | None = None

    def plain_summary(self, horizon: int | None = None) -> str:
        self.horizon = horizon
        return f"Từ 01/2015 đến 10/2026, {self.tag}: 12/40 lần giá cao hơn sau 1 tháng."

    def detail_lines(self) -> list[str]:
        return [f"{self.tag}: n = 40, P10 −5,0%, P50 +1,0%, P90 +6,0%"]

    def warnings(self) -> list[str]:
        return []


class FakeStatsService:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self._result = result
        self._error = error

    async def _hit(self, name: str, *args: Any) -> Any:
        self.calls.append((name, args))
        if self._error is not None:
            raise self._error
        return self._result if self._result is not None else _Report(name)

    async def baserate(self, ticker: str, condition: Any) -> Any:
        return await self._hit("baserate", ticker, condition)

    async def drawdown(self, ticker: str) -> Any:
        return await self._hit("drawdown", ticker)

    async def valuation(self, ticker: str) -> Any:
        return await self._hit("valuation", ticker)

    async def vol_regime(self, ticker: str) -> Any:
        return await self._hit("vol_regime", ticker)

    async def liquidity(self, ticker: str, position_value: float | None = None) -> Any:
        return await self._hit("liquidity", ticker, position_value)

    async def event_study(self, ticker: str, kind: str) -> Any:
        return await self._hit("event_study", ticker, kind)

    async def seasonality(self, ticker: str) -> Any:
        return await self._hit("seasonality", ticker)

    async def breadth(self) -> Any:
        return await self._hit("breadth")


def _interaction(user_id: int = 111) -> MagicMock:
    it = MagicMock(spec=discord.Interaction)
    it.user = SimpleNamespace(id=user_id)
    it.response = MagicMock()
    it.response.is_done.return_value = False
    it.response.defer = AsyncMock()
    it.response.send_message = AsyncMock()
    it.followup = MagicMock()
    it.followup.send = AsyncMock()
    return it


def _cog(service: FakeStatsService) -> StatsCog:
    return StatsCog(MagicMock(spec=commands.Bot), stats_service=service, glossary=FakeGlossary())


def _sent_embed(it: MagicMock) -> discord.Embed:
    it.followup.send.assert_awaited_once()
    return it.followup.send.await_args.kwargs["embed"]


async def test_baserate_preset_and_horizon_reach_the_service() -> None:
    svc = FakeStatsService()
    cog = _cog(svc)
    it = _interaction()
    await cog.baserate.callback(  # type: ignore[call-arg]
        cog,
        it,
        " hpg ",
        app_commands.Choice(name="Giảm ≥20% từ đỉnh 250 phiên", value="dd20"),
        app_commands.Choice(name="3 tháng", value=60),
    )
    it.response.defer.assert_awaited_once()
    (name, (ticker, condition)) = svc.calls[0]
    assert (name, ticker) == ("baserate", "HPG")
    assert condition == DrawdownFromHigh(window=250, op="lte", threshold=-0.2)
    embed = _sent_embed(it)
    assert embed.title == "Base rate · HPG"
    assert embed.description.startswith("Từ 01/2015")  # summary first
    assert embed.fields[0].value == CONDITION_PRESETS["dd20"][0]
    assert embed.footer.text.splitlines()[0] == FOOTER  # disclaimer kept, terms line below


async def test_baserate_defaults_to_no_condition_and_one_month() -> None:
    svc = FakeStatsService()
    result = _Report("baserate")
    svc._result = result
    cog = _cog(svc)
    await cog.baserate.callback(cog, _interaction(), "FPT")  # type: ignore[call-arg]
    condition = svc.calls[0][1][1]
    assert isinstance(condition, Always)
    assert result.horizon == 20


def test_presets_cover_the_plan_and_have_plain_labels() -> None:
    assert set(CONDITION_PRESETS) == {
        "none",
        "dd20",
        "above_ma200",
        "below_ma50",
        "volume_2x",
        "rsi_lt30",
        "rsi_gt70",
    }
    for label, condition in CONDITION_PRESETS.values():
        assert len(label) <= 100 and not find_forbidden(label)
        assert not find_forbidden(condition.label_vi())


@pytest.mark.parametrize(
    ("command", "args", "expected"),
    [
        ("drawdown", ("vnm",), ("drawdown", ("VNM",))),
        ("valuation", ("VCB",), ("valuation", ("VCB",))),
        ("volregime", ("SSI",), ("vol_regime", ("SSI",))),
        ("liquidity", ("HPG", 5e9), ("liquidity", ("HPG", 5e9))),
        ("liquidity", ("HPG",), ("liquidity", ("HPG", None))),
        (
            "event",
            ("MWG", app_commands.Choice(name="GDKHQ", value="ex_date")),
            ("event_study", ("MWG", "ex_date")),
        ),
        ("seasonality", ("VNM",), ("seasonality", ("VNM",))),
        ("breadth", (), ("breadth", ())),
    ],
)
async def test_command_calls_the_service(command: str, args: tuple, expected: tuple) -> None:  # type: ignore[type-arg]
    svc = FakeStatsService()
    cog = _cog(svc)
    it = _interaction()
    await getattr(cog, command).callback(cog, it, *args)
    assert svc.calls == [expected]
    assert _sent_embed(it).footer.text.splitlines()[0] == FOOTER


async def test_unavailable_is_shown_as_missing_data() -> None:
    svc = FakeStatsService(result=Unavailable(reason="Chưa có dữ liệu giá của ABC."))
    cog = _cog(svc)
    it = _interaction()
    await cog.drawdown.callback(cog, it, "ABC")  # type: ignore[call-arg]
    embed = _sent_embed(it)
    assert embed.description == UNAVAILABLE_PREFIX + "Chưa có dữ liệu giá của ABC."


async def test_invalid_ticker_never_reaches_the_service() -> None:
    svc = FakeStatsService()
    cog = _cog(svc)
    it = _interaction()
    await cog.valuation.callback(cog, it, "<@everyone>")  # type: ignore[call-arg]
    assert svc.calls == []
    assert it.followup.send.await_args.kwargs["ephemeral"] is True


async def test_service_error_sends_generic_message_without_exception_text() -> None:
    svc = FakeStatsService(error=RuntimeError("secret-db-password"))
    cog = _cog(svc)
    it = _interaction()
    await cog.seasonality.callback(cog, it, "HPG")  # type: ignore[call-arg]
    embed = _sent_embed(it)
    assert "secret" not in (embed.description or "")
    assert "Không tính được" in (embed.description or "")


def test_normalize_ticker() -> None:
    assert normalize_ticker(" fpt ") == "FPT"
    assert normalize_ticker("E1VFVN30") == "E1VFVN30"
    assert normalize_ticker("a b") is None
    assert normalize_ticker("") is None


async def test_commands_are_owner_only(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "owner_user_id", "111")
    bot = commands.Bot(
        command_prefix="/", intents=discord.Intents.default(), tree_cls=OwnerOnlyTree
    )
    await bot.add_cog(StatsCog(bot, stats_service=FakeStatsService(), glossary=FakeGlossary()))
    assert isinstance(bot.tree, OwnerOnlyTree)
    assert {c.name for c in bot.tree.get_commands()} >= STATS_COMMANDS

    stranger = _interaction(222)
    assert await bot.tree.interaction_check(stranger) is False
    stranger.response.send_message.assert_awaited_once()
    assert await bot.tree.interaction_check(_interaction(111)) is True


def test_help_lists_every_stats_command() -> None:
    from src.bot.commands.help_data import HELP_DATA

    usages = " ".join(c["usage"] for c in HELP_DATA["stats"]["commands"])
    for name in STATS_COMMANDS:
        assert f"/{name}" in usages
