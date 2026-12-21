"""The Discord client: connects to Discord and registers the slash commands."""

import discord
from discord import app_commands

from bot.commands import register_commands
from config import Settings
from storage.store import Storage


class GroceryBot(discord.Client):
    """A Discord client that holds the bot's slash commands."""

    def __init__(self, settings: Settings, storage: Storage) -> None:
        # Slash commands need no special permissions (intents), so the defaults are enough.
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        register_commands(self.tree, storage, settings)

    async def setup_hook(self) -> None:
        """Runs once after logging in: send our command list to Discord."""
        await self.tree.sync()

    async def on_ready(self) -> None:
        """Runs when the bot is connected and ready."""
        print(f"Logged in as {self.user}. Try /ping in your server.")
