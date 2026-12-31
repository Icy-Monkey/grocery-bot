"""The Discord client: connects to Discord, registers commands, handles errors."""

import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

from bot import chat
from bot.commands import register_commands
from bot.commands.common import send
from bot.parsing import parse_split
from bot.reminder_loop import CHECK_EVERY_MINUTES, post_due_reminders
from config import Settings
from core.errors import GroceryError
from services.chat import ChatService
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
        self.service = service
        self.chat = ChatService(service, parse_split)
        register_commands(self.tree, service, settings)

    async def on_message(self, message: discord.Message) -> None:
        """Runs for every message the bot can see; it answers the ones that @mention it."""
        if self.user is not None and chat.is_for_me(message, self.user):
            await chat.answer(message, self.user, self.chat, self.service)

    async def setup_hook(self) -> None:
        """Runs once after logging in: send our command list to Discord, start the reminder clock."""
        await self.tree.sync()
        self.reminder_clock.start()

    @tasks.loop(minutes=CHECK_EVERY_MINUTES)
    async def reminder_clock(self) -> None:
        """Every few minutes: post any weekly check-ins that are due."""
        try:
            await post_due_reminders(self, self.service, datetime.now(timezone.utc))
        except Exception:
            log.exception("Reminder check failed; trying again next time")

    @reminder_clock.before_loop
    async def _wait_until_ready(self) -> None:
        await self.wait_until_ready()

    async def on_ready(self) -> None:
        """Runs when the bot is connected and ready."""
        log.info("Logged in as %s. Try /ping in your server.", self.user)
