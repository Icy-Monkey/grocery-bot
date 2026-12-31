"""The group's grocery store: /store (pick one near you) and /find (price, sale, aisle, stock)."""

import asyncio

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import group_id, send
from core.errors import GroceryError
from core.store import zip_code
from services.grocery import GroceryService
from services.store import NOT_SET_UP, StoreService


def register(tree: app_commands.CommandTree, service: GroceryService, stores: StoreService | None) -> None:
    def require_stores() -> StoreService:
        if stores is None or not stores.connected:
            raise GroceryError(NOT_SET_UP)
        return stores

    @tree.command(name="store", description="Pick the Fred Meyer or QFC you shop at, or see which one you picked")
    @app_commands.guild_only()
    @app_commands.describe(
        zip="Your 5-digit zip code (leave empty to see your current store)",
        chain="Fred Meyer or QFC (leave empty for any Kroger store)",
        number="Which store from the list (1 = the nearest)",
    )
    async def store(
        interaction: discord.Interaction,
        zip: str | None = None,
        chain: str | None = None,
        number: app_commands.Range[int, 1, 5] = 1,
    ) -> None:
        group = group_id(service, interaction)
        if zip is None:
            current = stores.store_for(group) if stores is not None else None
            await send(interaction, formatting.store_status(current), private=True)
            return
        catalog = require_stores()
        await interaction.response.defer()  # asking Kroger can take longer than Discord's 3 seconds
        nearby = await asyncio.to_thread(catalog.stores_near, zip, chain)  # internet only, no database
        if number > len(nearby):
            raise GroceryError(f"There are only {len(nearby)} stores in the list. Pick a number from 1 to {len(nearby)}.")
        chosen = catalog.choose_store(group, nearby[number - 1])
        await send(interaction, formatting.store_chosen(chosen, nearby, zip_code(zip) or zip.strip()))

    @tree.command(name="find", description="Price, sale, aisle and stock for an item at your store")
    @app_commands.guild_only()
    @app_commands.describe(item="What to look for, like eggs or Lactaid 2% milk")
    async def find(interaction: discord.Interaction, item: str) -> None:
        catalog = require_stores()
        shop = catalog.require_store(group_id(service, interaction))  # database: stays on this thread
        await interaction.response.defer()
        result = await asyncio.to_thread(catalog.find_at, shop, item)  # only the internet call waits elsewhere
        await send(interaction, formatting.found(result))
