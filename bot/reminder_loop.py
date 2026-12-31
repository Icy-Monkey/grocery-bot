"""Posting due weekly check-ins. The bot calls post_due_reminders every few minutes."""

import logging
from datetime import datetime

import discord

from bot import formatting
from services.grocery import GroceryService

log = logging.getLogger(__name__)

CHECK_EVERY_MINUTES = 5


async def post_due_reminders(client: discord.Client, service: GroceryService, now: datetime) -> int:
    """Post every check-in that's due. Returns how many were posted."""
    posted = 0
    for due in service.due_reminders(now):
        try:
            channel = client.get_channel(due.channel_id) or await client.fetch_channel(due.channel_id)
            await channel.send(formatting.fit_message(formatting.weekly_reminder(due)))
            posted += 1
        except discord.DiscordException:
            # The channel was deleted or the bot lost access. Skip this week instead of
            # retrying every few minutes; /reminders on in a working channel fixes it.
            log.warning("Couldn't post the weekly check-in for group %s", due.group_id, exc_info=True)
        service.mark_reminder_sent(due.group_id, now)
    return posted
