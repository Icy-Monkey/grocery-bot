"""Joining and leaving the group: /join, /leave, and /join-as in test mode."""

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import group_and_member, group_id, send
from services.grocery import GroceryService


def register(tree: app_commands.CommandTree, service: GroceryService, test_commands: bool) -> None:
    @tree.command(name="join", description="Join the group so you can be part of splits")
    @app_commands.guild_only()
    async def join(interaction: discord.Interaction) -> None:
        result = service.join(
            group_id(service, interaction), interaction.user.id, interaction.user.display_name
        )
        await send(interaction, formatting.joined(result))

    @tree.command(name="leave", description="Leave the group (settle up first)")
    @app_commands.guild_only()
    async def leave(interaction: discord.Interaction) -> None:
        group, actor = group_and_member(service, interaction)
        await send(interaction, formatting.left(service.leave(group, actor)))

    if not test_commands:
        return

    @tree.command(name="join-as", description="(Test mode) Add a pretend roommate")
    @app_commands.guild_only()
    @app_commands.describe(name="The pretend roommate's name")
    async def join_as(interaction: discord.Interaction, name: app_commands.Range[str, 1, 32]) -> None:
        result = service.join_as(group_id(service, interaction), name)
        await send(interaction, formatting.joined(result, pretend=True))
