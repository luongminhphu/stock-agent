"""Glossary on Discord (PR 3D): terms footer, "📖 Giải thích" button, /hoi, /settings level."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands
from discord.ext import commands

from src.bot import glossary_ui
from src.bot.access import DENIED_MESSAGE, OwnerOnlyTree
from src.bot.brief_delivery import DiscordBriefDelivery
from src.bot.commands import glossary as glossary_cmd
from src.bot.commands.briefing import BriefFeedbackView, build_brief_embeds
from src.bot.commands.glossary import UNKNOWN_TERM, GlossaryCog
from src.bot.commands.stats_embeds import EMBED_TOTAL_LIMIT, FOOTER, build_stats_embed
from src.bot.glossary_ui import (
    EXPLAIN_FAILED,
    EXPLAIN_LABEL,
    MAX_FOOTER_TERMS,
    TERMS_PREFIX,
    ExplainButton,
    ExplainView,
    annotate_embeds,
    build_explain_embed,
    detect_terms,
)
from src.glossary.service import seed_index
from src.glossary.terms import Term, build_index
from src.glossary.terms_vi import SEED_TERMS
from src.platform.config import settings
from src.stats.language import find_forbidden
from tests.bot.fakes_glossary import FakeGlossary

OWNER = 111


@pytest.fixture(autouse=True)
def owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "owner_user_id", str(OWNER))


def _interaction(user_id: int = OWNER) -> MagicMock:
    it = MagicMock(spec=discord.Interaction)
    it.user = SimpleNamespace(id=user_id)
    it.command = None
    it.response = MagicMock()
    it.response.is_done.return_value = False
    it.response.defer = AsyncMock()
    it.response.send_message = AsyncMock()
    it.followup = MagicMock()
    it.followup.send = AsyncMock()
    return it


class _Report:
    def plain_summary(self) -> str:
        return "Từ 2015 đến 2026, sau khi giảm 20% từ đỉnh, 24/40 đợt giá cao hơn sau 1 tháng."

    def detail_lines(self) -> list[str]:
        return ["n = 40 đợt, P10 −8,0%, P50 +1,0%, P90 +12,0%", "Max drawdown −35%"]

    def warnings(self) -> list[str]:
        return ["Drawdown hiện tại −22%."]


def _footer_lines(embed: discord.Embed) -> list[str]:
    return (embed.footer.text or "").splitlines()


# ── footer ───────────────────────────────────────────────────────────────────


def test_footer_lists_terms_under_the_disclaimer() -> None:
    embed = build_stats_embed("Base rate · HPG", _Report())
    summary = embed.description
    keys = annotate_embeds([embed], seed_index())
    first, terms = _footer_lines(embed)
    assert first == FOOTER
    assert terms.startswith(TERMS_PREFIX)
    names = terms.removeprefix(TERMS_PREFIX).split(" · ")
    assert names[0] == "Base rate"  # title term first
    assert "P10 / P90" in names and "Drawdown" in names and "Max drawdown" in names
    assert {"base_rate", "p10_p90", "drawdown", "max_drawdown"} <= set(keys)
    assert embed.description == summary  # the plain summary is untouched and still first


def test_footer_caps_terms_and_marks_the_rest() -> None:
    text = " ".join(t.term for t in SEED_TERMS[:20] if t.level == "co_ban")
    embed = discord.Embed(title="x", description=text)
    embed.set_footer(text=FOOTER)
    keys = annotate_embeds([embed], seed_index())
    line = _footer_lines(embed)[1]
    shown = line.removeprefix(TERMS_PREFIX).split(" · ")
    assert shown[-1] == "…"
    assert len(shown) - 1 == MAX_FOOTER_TERMS
    assert len(keys) > MAX_FOOTER_TERMS  # the button explains every detected term


def test_footer_respects_discord_limits() -> None:
    embed = discord.Embed(title="Base rate", description="Drawdown " + "a" * 3900)
    embed.set_footer(text="f" * 2030)
    annotate_embeds([embed], seed_index())
    assert len(embed.footer.text or "") <= 2048
    big = discord.Embed(title="Base rate", description="Drawdown " + "a" * 4000)
    big.add_field(name="n", value="b" * 1000)
    big.add_field(name="n", value="c" * 900)
    big.set_footer(text=FOOTER)
    assert len(big) < EMBED_TOTAL_LIMIT
    annotate_embeds([big], seed_index())
    assert len(big) <= EMBED_TOTAL_LIMIT


def test_no_terms_leaves_footer_alone() -> None:
    embed = discord.Embed(title="Xin chào", description="Không có gì đặc biệt.")
    embed.set_footer(text=FOOTER)
    assert annotate_embeds([embed], seed_index()) == ()
    assert embed.footer.text == FOOTER


def test_detection_keeps_diacritics_and_footer_text_is_not_scanned() -> None:
    embed = discord.Embed(title="x", description="Mà giá sẵn sàng.")
    embed.set_footer(text="Base rate")
    assert detect_terms(seed_index(), [embed]) == []


def test_brief_pages_each_get_their_terms() -> None:
    from src.ai.schemas import BriefOutput

    brief = BriefOutput(
        headline="VN-Index giảm, Drawdown của danh mục −5%",
        summary="Market breadth yếu.",
        extremes=[f"Mã {i}: Volume gấp đôi TB20" for i in range(300)],
    )
    embeds = build_brief_embeds(brief, phase="eod")
    assert len(embeds) > 1
    annotate_embeds(embeds, seed_index())
    for i, embed in enumerate(embeds):
        lines = _footer_lines(embed)
        assert lines[0].endswith(f"({i + 1}/{len(embeds)})")
        assert len(lines) == 2 and lines[1].startswith(TERMS_PREFIX)


# ── explain button ───────────────────────────────────────────────────────────


async def test_explain_view_is_owner_only() -> None:
    view = ExplainView(("drawdown",), FakeGlossary())
    stranger = _interaction(222)
    assert await view.interaction_check(stranger) is False
    stranger.response.send_message.assert_awaited_once_with(DENIED_MESSAGE, ephemeral=True)
    assert await view.interaction_check(_interaction()) is True
    (button,) = view.children
    assert isinstance(button, ExplainButton) and button.label == EXPLAIN_LABEL


async def test_explain_click_is_ephemeral_and_level_aware() -> None:
    fake = FakeGlossary()
    view = ExplainView(("drawdown", "p10_p90"), fake)
    (button,) = view.children
    it = _interaction()
    await button.callback(it)  # type: ignore[union-attr]
    kwargs = it.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    embed = kwargs["embed"]
    by_name = {f.name: f.value for f in embed.fields}
    assert "Ví dụ: " in by_name["Drawdown"]
    p10 = next(v for n, v in by_name.items() if n.startswith("P10 / P90"))
    assert "Ví dụ" not in p10  # co_ban hides the example of a chuyen_sau term
    assert "Cơ bản" in (embed.footer.text or "")

    fake.levels[str(OWNER)] = "chuyen_sau"
    it2 = _interaction()
    await button.callback(it2)  # type: ignore[union-attr]
    embed2 = it2.response.send_message.await_args.kwargs["embed"]
    assert all("Ví dụ: " in (f.value or "") for f in embed2.fields)


async def test_explain_failure_sends_generic_text() -> None:
    view = ExplainView(("drawdown",), FakeGlossary(fail=True))
    (button,) = view.children
    it = _interaction()
    await button.callback(it)  # type: ignore[union-attr]
    kwargs = it.response.send_message.await_args.kwargs
    assert kwargs == {"ephemeral": True, "content": EXPLAIN_FAILED}


def test_explain_embed_fits_discord_limits() -> None:
    long = Term(
        key="dai",
        term="Dài" * 200,
        definition="Một câu rất dài " * 200 + ".",
        example="e" * 3000,
        why="w",
    )
    embed = build_explain_embed([long] * 12, "chuyen_sau")
    assert len(embed) <= EMBED_TOTAL_LIMIT
    assert len(embed.fields) <= 25
    assert all(len(f.value or "") <= 1024 and len(f.name or "") <= 256 for f in embed.fields)
    assert "/hoi" in (embed.description or "")


async def test_explain_view_timeout_disables_and_edits() -> None:
    view = ExplainView(("drawdown",), FakeGlossary())
    view.message = MagicMock()
    view.message.edit = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "gone"))
    await view.on_timeout()
    assert all(getattr(c, "disabled", False) for c in view.children)
    view.message.edit.assert_awaited_once()


async def test_brief_feedback_keeps_explain_button(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.bot.commands.briefing as briefing

    def _no_db() -> Any:
        raise RuntimeError("no db")

    monkeypatch.setattr(briefing, "get_session", _no_db)
    view = BriefFeedbackView(snapshot_id=1, user_id="111", explain=("drawdown",), glossary=None)
    it = _interaction()
    it.message = MagicMock()
    it.message.edit = AsyncMock()
    await view._record(it, outcome="acted")
    explain = [c for c in view.children if isinstance(c, ExplainButton)]
    others = [c for c in view.children if not isinstance(c, ExplainButton)]
    assert len(explain) == 1 and not explain[0].disabled
    assert others and all(getattr(c, "disabled", False) for c in others)
    assert not view.is_finished()  # still listening for the explain button


async def test_scheduled_brief_gets_footer_and_explain_view() -> None:
    from src.ai.schemas import BriefOutput

    channel = MagicMock()
    channel.send = AsyncMock()
    client = MagicMock()
    client.get_channel.return_value = channel
    delivery = DiscordBriefDelivery(1, 2, glossary=FakeGlossary())
    delivery.set_client(client)
    await delivery.deliver(BriefOutput(headline="Drawdown của VN-Index −8%"), phase="morning")
    kwargs = channel.send.await_args.kwargs
    assert isinstance(kwargs["view"], ExplainView)
    assert _footer_lines(kwargs["embed"])[1] == f"{TERMS_PREFIX}Drawdown · VN-Index"


# ── /hoi ─────────────────────────────────────────────────────────────────────


def _cog(fake: FakeGlossary | None = None) -> GlossaryCog:
    return GlossaryCog(MagicMock(spec=commands.Bot), glossary=fake or FakeGlossary())


async def test_hoi_autocomplete_is_diacritics_insensitive() -> None:
    cog = _cog()
    choices = await cog.hoi_autocomplete(_interaction(), "cat lo")
    assert choices and choices[0].value == "stop_loss"
    assert all(len(c.name) <= 100 and len(c.value) <= 100 for c in choices)
    everything = await cog.hoi_autocomplete(_interaction(), "")
    assert 0 < len(everything) <= 25
    assert await _cog(FakeGlossary(fail=True)).hoi_autocomplete(_interaction(), "x") == []


async def test_hoi_known_term_is_ephemeral_with_full_card() -> None:
    cog = _cog()
    it = _interaction()
    await cog.hoi.callback(cog, it, "CẮT LỖ")  # type: ignore[arg-type]
    kwargs = it.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    embed = kwargs["embed"]
    term = seed_index().get("stop_loss")
    assert term is not None
    assert embed.description == term.definition
    names = [f.name for f in embed.fields]
    assert names[:3] == ["Ví dụ", "Vì sao quan trọng", "Cấp độ"]


async def test_hoi_unknown_term() -> None:
    cog = _cog()
    it = _interaction()
    await cog.hoi.callback(cog, it, "**zzz** @everyone")  # type: ignore[arg-type]
    kwargs = it.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert kwargs["embed"].title == UNKNOWN_TERM
    assert "web" in (kwargs["embed"].description or "")


async def test_hoi_shows_ai_label() -> None:
    ai_term = Term(
        key="free_float",
        term="Free float",
        definition="Free float là phần cổ phiếu được tự do giao dịch trên Market.",
        example="Mã có 100 triệu cổ phiếu, 30 triệu tự do giao dịch thì Free float là 30%.",
        why="Free float thấp thì giá dễ biến động mạnh.",
        source="ai",
        ai_explained=True,
    )
    fake = FakeGlossary()
    index = build_index((*SEED_TERMS, ai_term))

    async def _index() -> Any:
        return index

    fake.index = _index  # type: ignore[method-assign]
    cog = _cog(fake)
    it = _interaction()
    await cog.hoi.callback(cog, it, "free float")  # type: ignore[arg-type]
    embed = it.response.send_message.await_args.kwargs["embed"]
    assert "AI giải thích" in (embed.footer.text or "")


async def test_hoi_failure_hides_exception_text() -> None:
    cog = _cog(FakeGlossary(fail=True))
    it = _interaction()
    await cog.hoi.callback(cog, it, "Drawdown")  # type: ignore[arg-type]
    args = it.response.send_message.await_args
    assert "secret" not in str(args)
    assert args.kwargs["ephemeral"] is True


# ── /settings level ──────────────────────────────────────────────────────────


async def test_settings_level_persists_through_the_service() -> None:
    fake = FakeGlossary()
    cog = _cog(fake)
    it = _interaction()
    choice = app_commands.Choice(name="Chuyên sâu", value="chuyen_sau")
    await cog.settings_level.callback(cog, it, choice)  # type: ignore[arg-type]
    assert fake.set_calls == [(str(OWNER), "chuyen_sau")]
    kwargs = it.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is True and "Chuyên sâu" in kwargs["embed"].title

    it2 = _interaction()
    await cog.settings_level.callback(cog, it2, None)  # type: ignore[arg-type]
    assert "Chuyên sâu" in it2.response.send_message.await_args.kwargs["embed"].title
    assert fake.set_calls == [(str(OWNER), "chuyen_sau")]


async def test_settings_level_failure_is_generic() -> None:
    cog = _cog(FakeGlossary(fail=True))
    it = _interaction()
    choice = app_commands.Choice(name="Cơ bản", value="co_ban")
    await cog.settings_level.callback(cog, it, choice)  # type: ignore[arg-type]
    assert "secret" not in str(it.response.send_message.await_args)


def test_level_choices_have_vietnamese_labels() -> None:
    labels = {c.value: c.name for c in glossary_cmd._LEVEL_CHOICES}
    assert labels == {"co_ban": "Cơ bản", "chuyen_sau": "Chuyên sâu"}


async def test_commands_registered_and_owner_only() -> None:
    bot = commands.Bot(
        command_prefix="/", intents=discord.Intents.default(), tree_cls=OwnerOnlyTree
    )
    await bot.add_cog(GlossaryCog(bot, glossary=FakeGlossary()))
    names = {c.name for c in bot.tree.get_commands()}
    assert {"hoi", "settings"} <= names
    group = bot.tree.get_command("settings")
    assert isinstance(group, app_commands.Group)
    assert [c.name for c in group.commands] == ["level"]
    assert await bot.tree.interaction_check(_interaction(222)) is False


def test_help_lists_glossary_commands() -> None:
    from src.bot.commands.help_data import HELP_DATA

    usages = " ".join(c["usage"] for c in HELP_DATA["glossary"]["commands"])
    assert "/hoi" in usages and "/settings level" in usages


# ── copy ─────────────────────────────────────────────────────────────────────


def test_no_forbidden_words_in_copy() -> None:
    from src.bot.commands.help_data import HELP_DATA

    texts: list[str] = [
        v for m in (glossary_ui, glossary_cmd) for v in vars(m).values() if isinstance(v, str)
    ]
    texts += list(glossary_cmd.LEVEL_INFO.values())
    group = HELP_DATA["glossary"]
    texts += [group["intro"], *(c["description"] for c in group["commands"])]
    for level in ("co_ban", "chuyen_sau"):
        embed = build_explain_embed(list(SEED_TERMS), level)  # type: ignore[arg-type]
        texts += [embed.footer.text or "", embed.description or ""]
    for text in texts:
        assert not find_forbidden(text), text
