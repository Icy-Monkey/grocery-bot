"""The bot's slash commands. Each command turns a Discord interaction into a reply."""

import discord
from discord import app_commands


def register_commands(tree: app_commands.CommandTree) -> None:
    """Add every slash command to the bot's command tree."""

    @tree.command(name="ping", description="Check that the bot is online")
    async def ping(interaction: discord.Interaction) -> None:
        await interaction.response.send_message("pong")
