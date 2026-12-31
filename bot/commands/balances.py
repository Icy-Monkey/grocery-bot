"""Running totals: /balance, /settle."""

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import group_and_member, person_autocomplete, send
from bot.parsing import parse_person
from services.grocery import GroceryService


def register(tree: app_commands.CommandTree, service: GroceryService) -> None:
    @tree.command(name="balance", description="Show who owes whom across all trips")
    @app_commands.guild_only()
    async def balance(interaction: discord.Interaction) -> None:
        group, actor = group_and_member(service, interaction)
        await send(interaction, formatting.balances(service.balances(group), viewer=actor))

    @tree.command(name="settle", description="Mark everything between you and someone as paid back")
    @app_commands.guild_only()
    @app_commands.describe(person="Who you paid back, or who paid you back")
    @app_commands.autocomplete(person=person_autocomplete(service))
    async def settle(interaction: discord.Interaction, person: str) -> None:
        group, actor = group_and_member(service, interaction)
        result = service.settle(group, actor, parse_person(person, interaction.user.id))
        await send(interaction, formatting.settled(result, actor))
