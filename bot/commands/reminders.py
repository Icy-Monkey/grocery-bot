"""Weekly check-ins: /reminders on, /reminders off, /reminders status."""

from datetime import datetime, timezone
from functools import cache
from typing import Literal
from zoneinfo import available_timezones

import discord
from discord import app_commands

from bot import formatting
from bot.commands.common import MAX_CHOICES, group_and_member, send
from services.grocery import GroceryService

Day = Literal["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]


@cache
def _all_timezones() -> tuple[str, ...]:
    """Every timezone name, sorted. Read from disk once (it takes ~15 ms), not per keystroke."""
    return tuple(sorted(available_timezones()))


async def timezone_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    typed = current.casefold().replace(" ", "_")
    matches = [name for name in _all_timezones() if typed in name.casefold()]
    return [app_commands.Choice(name=name, value=name) for name in matches[:MAX_CHOICES]]


CANT_POST = (
    "I can reply to commands here, but I'm not allowed to post in this channel on my own, "
    "so the weekly check-in would never arrive. Ask a server admin to give me **Send Messages** "
    "here, or run `/reminders on` in another channel."
)


def can_post_here(interaction: discord.Interaction) -> bool:
    """Can the bot send its own messages (not just command replies) in this channel?"""
    permissions = interaction.app_permissions
    if isinstance(interaction.channel, discord.Thread):
        return permissions.view_channel and permissions.send_messages_in_threads
    return permissions.view_channel and permissions.send_messages


def register(tree: app_commands.CommandTree, service: GroceryService) -> None:
    reminders = app_commands.Group(
        name="reminders", description="A weekly post with the shopping list and who owes whom", guild_only=True
    )

    @reminders.command(name="on", description="Post a weekly check-in in this channel")
    @app_commands.describe(
        day="Which day to post",
        hour="Hour on a 24-hour clock, e.g. 18 for 6pm",
        timezone="Your timezone, e.g. America/New_York (default UTC)",
    )
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    async def turn_on(
        interaction: discord.Interaction,
        day: Day,
        hour: app_commands.Range[int, 0, 23],
        timezone: str = "UTC",
    ) -> None:
        group, _ = group_and_member(service, interaction)
        if not can_post_here(interaction):
            await send(interaction, CANT_POST, private=True)
            return
        reminder = service.set_reminder(group, interaction.channel_id, day, hour, timezone, now=_now())
        await send(interaction, formatting.reminder_on(reminder))

    @reminders.command(name="off", description="Stop the weekly check-in")
    async def turn_off(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        service.stop_reminder(group)
        await send(interaction, formatting.reminder_off())

    @reminders.command(name="status", description="Show when the weekly check-in posts")
    async def status(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        await send(interaction, formatting.reminder_status(service.reminder(group)), private=True)

    tree.add_command(reminders)


def _now() -> datetime:
    return datetime.now(timezone.utc)
