"""All slash commands, grouped by area. A new feature area gets its own file here."""

from discord import app_commands

from bot.commands import balances, cart, general, members, paying, reminders, shopping, store
from config import Settings
from services.cart import CartService
from services.grocery import GroceryService
from services.store import StoreService


def register_commands(
    tree: app_commands.CommandTree,
    service: GroceryService,
    settings: Settings,
    stores: StoreService | None = None,
    carts: CartService | None = None,
) -> None:
    """Add every slash command to the bot's command tree."""
    general.register(tree)
    members.register(tree, service, test_commands=settings.enable_test_commands)
    shopping.register(tree, service, stores)
    paying.register(tree, service)
    balances.register(tree, service)
    reminders.register(tree, service)
    store.register(tree, service, stores)
    cart.register(tree, service, carts)
