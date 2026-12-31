"""A shopper's Kroger cart: /kroger link | finish | unlink, and /cart (fill my cart from the list).

The bot fills the cart; the shopper checks out and pays in the Kroger app, then runs /paid.
"""

import asyncio

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import group_and_member, send
from core.errors import GroceryError
from services.cart import CartService
from services.grocery import GroceryService
from services.store import NOT_SET_UP


def register(tree: app_commands.CommandTree, service: GroceryService, carts: CartService | None) -> None:
    def require_carts() -> CartService:
        if carts is None or not carts.connected:
            raise GroceryError(NOT_SET_UP)
        return carts

    kroger = app_commands.Group(name="kroger", description="Link your Kroger account, so /cart can fill your cart",
                                guild_only=True)

    @kroger.command(name="link", description="Get a private link to log in to Kroger")
    async def link(interaction: discord.Interaction) -> None:
        cart_service = require_carts()
        _, person = group_and_member(service, interaction)
        await send(interaction, formatting.kroger_link(cart_service.login_link(person)), private=True)

    @kroger.command(name="finish", description="Paste the address Kroger sent you to after logging in")
    @app_commands.describe(url="The whole address from your browser, starting with http://localhost:8000/callback")
    async def finish(interaction: discord.Interaction, url: str) -> None:
        cart_service = require_carts()
        _, person = group_and_member(service, interaction)
        code = cart_service.check_pasted(person, url)  # database and memory: this thread
        await interaction.response.defer(ephemeral=True)
        login = await asyncio.to_thread(cart_service.exchange, code)  # only Kroger waits elsewhere
        cart_service.save_login(person, login)
        await send(interaction, formatting.kroger_linked(), private=True)

    @kroger.command(name="unlink", description="Make the bot forget your Kroger login")
    async def unlink(interaction: discord.Interaction) -> None:
        cart_service = require_carts()
        _, person = group_and_member(service, interaction)
        await send(interaction, formatting.kroger_unlinked(cart_service.unlink(person)), private=True)

    tree.add_command(kroger)

    @tree.command(name="cart", description="Put the shopping list in your Kroger cart (you pay in the Kroger app)")
    @app_commands.guild_only()
    async def cart(interaction: discord.Interaction) -> None:
        cart_service = require_carts()
        group, person = group_and_member(service, interaction)
        plan = cart_service.prepare(group, person)  # database: this thread
        await interaction.response.defer()  # one Kroger search per item takes a few seconds
        filled = await asyncio.to_thread(cart_service.fill, plan)  # Kroger only
        await send(interaction, formatting.cart_filled(cart_service.finish(group, filled)))
