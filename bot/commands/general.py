"""General commands: /ping."""

import discord
from discord import app_commands

from bot.commands.common import send


def register(tree: app_commands.CommandTree) -> None:
    @tree.command(name="ping", description="Check that the bot is online")
    async def ping(interaction: discord.Interaction) -> None:
        await send(interaction, "pong")
