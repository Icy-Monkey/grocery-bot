"""The shopping list: /add, /remove, /price, /list, /exclude, /split, /repeat."""

import asyncio

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import (
    group_and_member,
    group_id,
    item_autocomplete,
    people_by_id,
    person_autocomplete,
    send,
)
from bot.parsing import parse_item_names, parse_person, parse_split
from core.money import format_cents, parse_cents
from services.grocery import GroceryService
from services.store import Estimate, StoreService

SPLIT_HELP = "Who shares it: everyone (default), me, or names / @mentions"
ITEM_HELP = "The item's name or number (pick from the suggestions)"


async def list_estimate(stores: StoreService | None, group: int, shopping) -> Estimate | None:
    """What the unpriced items would cost at the group's store, or None if there's no store or nothing to price.
    The database read stays here; only the store searches run on a helper thread."""
    if stores is None or not stores.connected or not shopping.unpriced:
        return None
    shop = stores.store_for(group)
    if shop is None:
        return None
    return await asyncio.to_thread(stores.estimate, shop, [item.name for item in shopping.unpriced])


def register(tree: app_commands.CommandTree, service: GroceryService, stores: StoreService | None = None) -> None:
    suggest_items = item_autocomplete(service)
    suggest_people = person_autocomplete(service)

    @tree.command(name="add", description="Add items to the list (separate several with commas)")
    @app_commands.guild_only()
    @app_commands.describe(
        item="What to add, e.g. milk   or   milk, eggs, bread",
        price="The price if you know it, e.g. 4.29",
        split=SPLIT_HELP,
    )
    async def add(
        interaction: discord.Interaction,
        item: str,
        price: str | None = None,
        split: str | None = None,
    ) -> None:
        group, actor = group_and_member(service, interaction)
        cents = parse_cents(price) if price else None
        items = service.add_items(group, actor, parse_item_names(item), cents, parse_split(split))
        await send(interaction, formatting.added(items, service.shopping_list(group)))

    @tree.command(name="remove", description="Take an item off the list")
    @app_commands.guild_only()
    @app_commands.describe(item=ITEM_HELP)
    @app_commands.autocomplete(item=suggest_items)
    async def remove(interaction: discord.Interaction, item: str) -> None:
        group, actor = group_and_member(service, interaction)
        removed = service.remove_item(group, actor, item)
        await send(interaction, f"Removed **{formatting.item_name(removed)}** from the list.")

    @tree.command(name="price", description="Set or change an item's price")
    @app_commands.guild_only()
    @app_commands.describe(item=ITEM_HELP, amount="The price, e.g. 3.99, or 'last' for last time's price")
    @app_commands.autocomplete(item=suggest_items)
    async def price(interaction: discord.Interaction, item: str, amount: str) -> None:
        group, actor = group_and_member(service, interaction)
        if amount.strip().lower() in ("last", "same"):
            updated = service.set_price_to_last(group, actor, item)
        else:
            updated = service.set_price(group, actor, item, parse_cents(amount))
        await send(
            interaction,
            f"**{formatting.item_name(updated)}** is now {format_cents(updated.price_cents)}.",
        )

    @tree.command(name="list", description="Show the grocery list")
    @app_commands.guild_only()
    async def list_items(interaction: discord.Interaction) -> None:
        group = group_id(service, interaction)
        shopping = service.shopping_list(group)
        if shopping.unpriced and stores is not None and stores.connected and stores.store_for(group):
            await interaction.response.defer()  # asking the store can take a moment
        estimate = await list_estimate(stores, group, shopping)
        await send(interaction, formatting.shopping_list(shopping, estimate))

    @tree.command(name="exclude", description="Leave someone out of an item's split")
    @app_commands.guild_only()
    @app_commands.describe(item=ITEM_HELP, person="Who to leave out (a name, @mention, or me)")
    @app_commands.autocomplete(item=suggest_items, person=suggest_people)
    async def exclude(interaction: discord.Interaction, item: str, person: str) -> None:
        group, actor = group_and_member(service, interaction)
        updated, left_out = service.exclude(group, actor, item, parse_person(person, interaction.user.id))
        split = formatting.describe_split(updated, people_by_id(service, group))
        await send(
            interaction,
            f"Left {formatting.name(left_out)} out of **{formatting.item_name(updated)}**. "
            f"It's now split among {split}.",
        )

    @tree.command(name="split", description="Change who shares an item")
    @app_commands.guild_only()
    @app_commands.describe(item=ITEM_HELP, who=SPLIT_HELP)
    @app_commands.autocomplete(item=suggest_items)
    async def split(interaction: discord.Interaction, item: str, who: str) -> None:
        group, actor = group_and_member(service, interaction)
        updated = service.change_split(group, actor, item, parse_split(who))
        split_text = formatting.describe_split(updated, people_by_id(service, group))
        await send(interaction, f"**{formatting.item_name(updated)}** is now split among {split_text}.")

    @tree.command(name="repeat", description="Put everything from the last trip back on the list")
    @app_commands.guild_only()
    async def repeat(interaction: discord.Interaction) -> None:
        group, actor = group_and_member(service, interaction)
        items = service.repeat_last_trip(group, actor)
        await send(interaction, formatting.repeated(items, service.shopping_list(group)))
