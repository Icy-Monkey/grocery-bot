"""The Discord client: connects to Discord, registers commands, handles errors."""

import asyncio
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

from ai.ollama import OllamaReader
from bot import chat
from bot.commands import register_commands
from bot.commands.common import send
from bot.parsing import parse_person, parse_split
from bot.reminder_loop import CHECK_EVERY_MINUTES, post_due_reminders
from config import Settings
from core.errors import GroceryError
from services.cart import CartService
from services.chat import ChatService
from services.grocery import GroceryService
from services.store import StoreService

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

    def __init__(
        self,
        settings: Settings,
        service: GroceryService,
        stores: StoreService | None = None,
        carts: CartService | None = None,
    ) -> None:
        super().__init__(
            # Slash commands need no special permissions (intents), so the defaults are enough.
            intents=discord.Intents.default(),
            # Never ping anyone, even if a name or item contains @everyone.
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.tree = GroceryCommandTree(self)
        self.service = service
        self.stores = stores  # the group's grocery store (Kroger); None or not connected = no store info
        self.chat = ChatService(service, parse_split, parse_person=parse_person)
        # A free AI model on this computer that helps read @mentions; None = word patterns only.
        self.reader = OllamaReader(settings.chat_ai_model, settings.chat_ai_url) if settings.chat_ai_model else None
        register_commands(self.tree, service, settings, stores, carts)

    async def on_message(self, message: discord.Message) -> None:
        """Runs for every message the bot can see; it answers the ones that @mention it."""
        if self.user is not None and chat.is_for_me(message, self.user):
            await chat.answer(message, self.user, self.chat, self.service, self.reader, self.stores)

    async def setup_hook(self) -> None:
        """Runs once after logging in: send our command list to Discord, start the reminder clock."""
        await self.tree.sync()
        self.reminder_clock.start()
        await self._log_store_status()
        if self.reader is not None:
            problem = await asyncio.to_thread(self.reader.check)
            if problem:
                log.warning("Chat AI is off: %s. @mentions use word patterns only.", problem)
            else:
                log.info("Chat AI is on: %s via Ollama helps read @mentions.", self.reader.model)

    async def _log_store_status(self) -> None:
        catalog = self.stores.catalog if self.stores is not None else None
        if catalog is None:
            log.info("Store info is off: add KROGER_CLIENT_ID and KROGER_CLIENT_SECRET to .env to turn on /find.")
            return
        check = getattr(catalog, "check", None)
        problem = await asyncio.to_thread(check) if check else None
        if problem:
            log.warning("Store info may not work: %s", problem)
        else:
            log.info("Store info is on: connected to Kroger (Fred Meyer, QFC...).")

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
