"""Shared test setup. pytest finds this file automatically.

A fixture is a setup function: any test that names it as a parameter gets
a fresh copy of what it returns.
"""

import asyncio
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock

import pytest
from discord import app_commands

from bot.client import GroceryBot
from config import Settings
from services.grocery import GroceryService
from storage.store import Storage

SERVER_ID = 111222333444555666
CHANNEL_ID = 222333444555666777


@dataclass(frozen=True)
class FakeUser:
    account_id: int
    display_name: str


JACKSON = FakeUser(1001, "Jackson")
SAM = FakeUser(1002, "Sam")


@dataclass(frozen=True)
class Reply:
    text: str
    private: bool
    file: object = None  # a discord.File, if the reply had an attachment


class FakeChat:
    """Runs slash commands like Discord would, without a network connection.

    Errors go through the bot's real error handler, so tests see exactly the
    reply a user would see.
    """

    def __init__(self, bot: GroceryBot, service: GroceryService) -> None:
        self.bot = bot
        self.service = service

    def interaction(self, user: FakeUser = JACKSON, server_id: int | None = SERVER_ID) -> MagicMock:
        interaction = MagicMock()
        interaction.guild_id = server_id
        interaction.channel_id = CHANNEL_ID
        interaction.user.id = user.account_id
        interaction.user.display_name = user.display_name
        interaction.response.is_done = MagicMock(return_value=False)
        interaction.response.send_message = AsyncMock()
        interaction.response.defer = AsyncMock()  # the "thinking..." placeholder
        interaction.followup.send = AsyncMock()
        return interaction

    def run(self, command_name: str, user: FakeUser = JACKSON, **options) -> Reply:
        """Run a command as `user` and return the bot's reply. Subcommands: "reminders on"."""
        group_name, _, sub_name = command_name.partition(" ")
        command = self.bot.tree.get_command(group_name)
        if sub_name and command is not None:
            command = command.get_command(sub_name)
        assert command is not None, f"/{command_name} isn't registered"
        interaction = self.interaction(user)

        async def invoke() -> None:
            try:
                await command.callback(interaction, **options)
            except Exception as error:
                await self.bot.tree.on_error(interaction, app_commands.CommandInvokeError(command, error))

        asyncio.run(invoke())
        call = interaction.response.send_message.call_args
        return Reply(
            text=call.args[0], private=call.kwargs.get("ephemeral", False), file=call.kwargs.get("file")
        )


@pytest.fixture
def db_path(tmp_path):
    """A database file in a temporary folder, never the real one."""
    return tmp_path / "test.db"


@pytest.fixture
def storage(db_path):
    """A Storage connected to a brand-new, fully migrated test database."""
    store = Storage.open(db_path)
    yield store
    store.close()


@pytest.fixture
def service(storage):
    return GroceryService(storage)


def make_bot(service: GroceryService, test_commands: bool = True) -> GroceryBot:
    settings = Settings(
        discord_token="fake-token", database_path="unused.db", enable_test_commands=test_commands
    )
    return GroceryBot(settings, service)


@pytest.fixture
def chat(service):
    """A fake Discord chat with the bot in test mode, backed by a temporary database."""
    return FakeChat(make_bot(service), service)
