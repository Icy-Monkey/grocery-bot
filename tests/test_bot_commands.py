"""Tests for the slash commands, using a fake Discord interaction (no network needed)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from bot.client import GroceryBot
from config import Settings

GUILD_ID = 111222333444555666
USER_ID = 999888777666555444


def make_bot(storage, test_commands: bool = True) -> GroceryBot:
    settings = Settings(
        discord_token="fake-token",
        database_path="unused.db",
        enable_test_commands=test_commands,
    )
    return GroceryBot(settings, storage)


def fake_interaction(user_id: int = USER_ID, name: str = "Jackson") -> MagicMock:
    """A stand-in for a Discord interaction that records what the bot replies."""
    interaction = MagicMock()
    interaction.guild_id = GUILD_ID
    interaction.user.id = user_id
    interaction.user.display_name = name
    interaction.response.send_message = AsyncMock()
    return interaction


def run_command(bot: GroceryBot, command_name: str, interaction: MagicMock, **options) -> str:
    """Run a slash command and return the text the bot replied with."""
    command = bot.tree.get_command(command_name)
    asyncio.run(command.callback(interaction, **options))
    return interaction.response.send_message.call_args.args[0]


# --- /ping ---


def test_ping_replies_pong(storage):
    assert run_command(make_bot(storage), "ping", fake_interaction()) == "pong"


# --- /join ---


def test_join_adds_you_to_the_group(storage):
    reply = run_command(make_bot(storage), "join", fake_interaction())

    group = storage.get_or_create_group(GUILD_ID)
    assert [p.display_name for p in storage.list_people(group)] == ["Jackson"]
    assert reply == "Welcome, Jackson! The group now has 1 person."


def test_join_twice_is_refused_kindly(storage):
    bot = make_bot(storage)
    run_command(bot, "join", fake_interaction())

    reply = run_command(bot, "join", fake_interaction())

    assert reply == "You're already in the group."
    assert len(storage.list_people(storage.get_or_create_group(GUILD_ID))) == 1


# --- /join-as (test mode) ---


def test_join_as_adds_a_pretend_roommate(storage):
    bot = make_bot(storage)
    run_command(bot, "join", fake_interaction())

    reply = run_command(bot, "join-as", fake_interaction(), name="Sam")

    people = storage.list_people(storage.get_or_create_group(GUILD_ID))
    assert [p.display_name for p in people] == ["Jackson", "Sam"]
    assert people[1].is_pretend
    assert reply == "Added pretend roommate Sam (test mode). The group now has 2 people."


def test_join_as_refuses_a_name_already_taken(storage):
    bot = make_bot(storage)
    run_command(bot, "join-as", fake_interaction(), name="Sam")

    reply = run_command(bot, "join-as", fake_interaction(), name="sam")

    assert "already in the group" in reply


def test_join_as_does_not_exist_when_test_mode_is_off(storage):
    bot = make_bot(storage, test_commands=False)

    assert bot.tree.get_command("join-as") is None
