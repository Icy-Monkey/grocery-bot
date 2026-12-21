"""The bot's slash commands. Each command turns a Discord interaction into a reply."""

import discord
from discord import app_commands

from config import Settings
from storage.store import Storage


def register_commands(
    tree: app_commands.CommandTree, storage: Storage, settings: Settings
) -> None:
    """Add every slash command to the bot's command tree."""

    @tree.command(name="ping", description="Check that the bot is online")
    async def ping(interaction: discord.Interaction) -> None:
        await interaction.response.send_message("pong")

    @tree.command(name="join", description="Join the group so you can be part of splits")
    @app_commands.guild_only()
    async def join(interaction: discord.Interaction) -> None:
        group = storage.get_or_create_group(interaction.guild_id)
        if storage.find_person_by_discord_id(group, interaction.user.id):
            await interaction.response.send_message("You're already in the group.")
            return
        person = storage.add_person(group, interaction.user.display_name, interaction.user.id)
        await interaction.response.send_message(
            f"Welcome, {person.display_name}! {_group_size(storage, group)}"
        )

    if settings.enable_test_commands:

        @tree.command(name="join-as", description="(Test mode) Add a pretend roommate")
        @app_commands.guild_only()
        @app_commands.describe(name="The pretend roommate's name")
        async def join_as(
            interaction: discord.Interaction, name: app_commands.Range[str, 1, 32]
        ) -> None:
            group = storage.get_or_create_group(interaction.guild_id)
            name = name.strip()
            if storage.find_person_by_name(group, name):
                await interaction.response.send_message(
                    f"Someone named {name} is already in the group. Try another name."
                )
                return
            storage.add_person(group, name)
            await interaction.response.send_message(
                f"Added pretend roommate {name} (test mode). {_group_size(storage, group)}"
            )


def _group_size(storage: Storage, group_id: int) -> str:
    """A sentence like 'The group now has 3 people.'"""
    count = len(storage.list_people(group_id))
    return f"The group now has {count} {'person' if count == 1 else 'people'}."
