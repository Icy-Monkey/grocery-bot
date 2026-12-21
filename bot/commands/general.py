"""General commands: /ping, /help."""

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import send


def register(tree: app_commands.CommandTree) -> None:
    @tree.command(name="ping", description="Check that the bot is online")
    async def ping(interaction: discord.Interaction) -> None:
        await send(interaction, "pong")

    @tree.command(name="help", description="Show how to use the bot and every command")
    async def help_command(interaction: discord.Interaction) -> None:
        # Built from the registered commands, so new commands appear automatically.
        # walk_commands includes subcommands; list "/reminders on" rather than the bare group.
        commands = [
            (command.qualified_name, command.description)
            for command in tree.walk_commands()
            if not isinstance(command, app_commands.Group)
        ]
        await send(interaction, formatting.help_text(commands), private=True)
