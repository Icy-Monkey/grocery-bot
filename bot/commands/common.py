"""Helpers shared by every command file: replying, finding the group, autocomplete."""

import discord
from discord import app_commands

from bot.formatting import describe_split, fit_message
from core.models import Person
from services.grocery import GroceryService

MAX_CHOICES = 25  # Discord shows at most 25 autocomplete suggestions


async def send(
    interaction: discord.Interaction,
    text: str,
    *,
    private: bool = False,
    file: discord.File | None = None,
) -> None:
    """Reply to a command. Private replies are only visible to the person who ran it."""
    text = fit_message(text)
    extra = {"file": file} if file else {}
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=private, **extra)
    else:
        await interaction.response.send_message(text, ephemeral=private, **extra)


def group_id(service: GroceryService, interaction: discord.Interaction) -> int:
    return service.group_for_server(interaction.guild_id)


def group_and_member(service: GroceryService, interaction: discord.Interaction) -> tuple[int, Person]:
    """The group for this server and the person running the command (who must have joined)."""
    group = group_id(service, interaction)
    return group, service.require_member(group, interaction.user.id, interaction.user.display_name)


def people_by_id(service: GroceryService, group: int) -> dict[int, Person]:
    return {person.id: person for person in service.people(group)}


def item_autocomplete(service: GroceryService):
    """Suggest items on the list as '#7 chips (Sam only)'; the chosen value is '#7'."""

    async def suggest(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        shopping = service.shopping_list(group_id(service, interaction))
        typed = current.casefold().lstrip("#")
        choices = []
        for item in shopping.items:
            if typed in item.name.casefold() or typed == str(item.id):
                label = f"#{item.id} {item.name} ({describe_split(item, shopping.people)})"
                choices.append(app_commands.Choice(name=label[:100], value=f"#{item.id}"))
        return choices[:MAX_CHOICES]

    return suggest


def person_autocomplete(service: GroceryService):
    """Suggest group members by name (works for pretend roommates too)."""

    async def suggest(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        typed = current.casefold()
        return [
            app_commands.Choice(name=person.display_name, value=person.display_name)
            for person in service.people(group_id(service, interaction))
            if typed in person.display_name.casefold()
        ][:MAX_CHOICES]

    return suggest
