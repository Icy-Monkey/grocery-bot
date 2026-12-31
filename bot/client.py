"""The Discord client: connects to Discord, registers commands, handles errors."""

import logging

import discord
from discord import app_commands

from bot.commands import register_commands
from bot.commands.common import send
from config import Settings
from core.errors import GroceryError
from services.grocery import GroceryService

log = logging.getLogger(__name__)

UNEXPECTED_ERROR = (
    "Sorry, something went wrong on my end. Please try again. "
    "If it keeps happening, check the bot's console for details."
)


class GroceryCommandTree(app_commands.CommandTree):
    """A command tree that turns errors into friendly, private replies."""

    async def on_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        cause = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        if isinstance(cause, GroceryError):
            message = str(cause)
        elif isinstance(cause, app_commands.NoPrivateMessage):
            message = "Use this command in a server channel, not in a direct message."
        else:
            log.error("Command failed", exc_info=error)
            message = UNEXPECTED_ERROR
        await send(interaction, message, private=True)


class GroceryBot(discord.Client):
    """A Discord client that holds the bot's slash commands."""

    def __init__(self, settings: Settings, service: GroceryService) -> None:
        super().__init__(
            # Slash commands need no special permissions (intents), so the defaults are enough.
            intents=discord.Intents.default(),
            # Never ping anyone, even if a name or item contains @everyone.
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.tree = GroceryCommandTree(self)
        register_commands(self.tree, service, settings)

    async def setup_hook(self) -> None:
        """Runs once after logging in: send our command list to Discord."""
        await self.tree.sync()

    async def on_ready(self) -> None:
        """Runs when the bot is connected and ready."""
        log.info("Logged in as %s. Try /ping in your server.", self.user)
