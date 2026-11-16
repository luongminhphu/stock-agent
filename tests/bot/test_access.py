"""Owner-only gate for Discord commands, buttons and reactions (SEC-11/12/13)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.bot import access
from src.bot.access import OwnerOnlyTree, is_owner
from src.platform.config import settings


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(settings, "owner_user_id", "111")


def _interaction(user_id: int):
    response = SimpleNamespace(is_done=lambda: False, send_message=AsyncMock())
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id), command=None, response=response, followup=MagicMock()
    )


def test_is_owner(owner):
    assert is_owner(111) and is_owner("111")
    assert not is_owner(222) and not is_owner(None)


def test_denied_when_owner_unset(monkeypatch):
    monkeypatch.setattr(settings, "owner_user_id", "")
    assert not is_owner(999)
    assert not is_owner(None)
    monkeypatch.setattr(settings, "owner_user_id", "   ")
    assert not is_owner(999)


async def test_tree_denies_non_owner(owner):
    tree = OwnerOnlyTree.__new__(OwnerOnlyTree)  # no client needed for the check
    stranger = _interaction(222)
    assert await OwnerOnlyTree.interaction_check(tree, stranger) is False
    stranger.response.send_message.assert_awaited_once()
    assert stranger.response.send_message.await_args.kwargs["ephemeral"] is True
    assert await OwnerOnlyTree.interaction_check(tree, _interaction(111)) is True


async def test_reaction_from_non_owner_is_ignored(owner):
    from src.bot.signal_reaction_listener import SignalReactionListener

    bot = MagicMock()
    bot.user.id = 1
    bot.get_channel = MagicMock()
    listener = SignalReactionListener.__new__(SignalReactionListener)
    listener._bot = bot
    event = SimpleNamespace(user_id=222, emoji="✅", channel_id=5, message_id=6)
    await listener._handle(event)
    bot.get_channel.assert_not_called()


def test_denied_message_is_vietnamese():
    assert "chủ sở hữu" in access.DENIED_MESSAGE
