"""Tests for the slash commands, using a fake Discord interaction (no network needed)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from bot.client import GroceryBot


def test_ping_is_registered():
    bot = GroceryBot()

    assert bot.tree.get_command("ping") is not None


def test_ping_replies_pong():
    ping = GroceryBot().tree.get_command("ping")
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()

    asyncio.run(ping.callback(interaction))

    interaction.response.send_message.assert_awaited_once_with("pong")
