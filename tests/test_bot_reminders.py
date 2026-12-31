"""Weekly check-ins through the bot: /reminders and the posting loop."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import discord

from bot.commands.reminders import timezone_autocomplete
from bot.formatting import hour_text
from bot.reminder_loop import post_due_reminders
from conftest import CHANNEL_ID, SAM

SUNDAY_6PM = datetime(2026, 12, 20, 18, 1, tzinfo=timezone.utc)


def fake_client(channel) -> MagicMock:
    client = MagicMock()
    client.get_channel = MagicMock(return_value=channel)
    client.fetch_channel = AsyncMock()
    return client


def fake_channel() -> MagicMock:
    channel = MagicMock()
    channel.send = AsyncMock()
    return channel


def test_turn_on_check_status_and_turn_off(chat):
    chat.run("join")

    on = chat.run("reminders on", day="sunday", hour=18, timezone="America/New_York")
    assert "every **Sunday at 6pm** (America/New_York)" in on.text
    assert f"<#{CHANNEL_ID}>" in on.text and not on.private

    status = chat.run("reminders status")
    assert "Sunday at 6pm" in status.text and status.private

    assert "off" in chat.run("reminders off").text
    assert "Weekly check-ins are off" in chat.run("reminders status").text
    assert "already off" in chat.run("reminders off").text


def test_bad_timezone_gets_a_friendly_private_reply(chat):
    chat.run("join")
    reply = chat.run("reminders on", day="sunday", hour=18, timezone="Moon/Base")
    assert "isn't a timezone" in reply.text and reply.private


def test_must_join_first(chat):
    reply = chat.run("reminders on", user=SAM, day="sunday", hour=18)
    assert reply.private and "/join" in reply.text


def test_loop_posts_the_list_and_balances_once(chat, service):
    chat.run("join")
    chat.run("add", item="milk")
    group = service.group_for_server(chat.interaction().guild_id)
    service.set_reminder(group, CHANNEL_ID, "sunday", 18, "UTC", now=SUNDAY_6PM - timedelta(hours=8))
    channel = fake_channel()
    client = fake_client(channel)

    assert asyncio.run(post_due_reminders(client, service, SUNDAY_6PM)) == 1
    text = channel.send.call_args.args[0]
    assert "Weekly grocery check-in" in text and "milk" in text
    client.get_channel.assert_called_with(CHANNEL_ID)

    assert asyncio.run(post_due_reminders(client, service, SUNDAY_6PM + timedelta(minutes=5))) == 0
    assert channel.send.call_count == 1


def test_loop_skips_a_broken_channel_without_retrying(chat, service):
    chat.run("join")
    group = service.group_for_server(chat.interaction().guild_id)
    service.set_reminder(group, CHANNEL_ID, "sunday", 18, "UTC", now=SUNDAY_6PM - timedelta(hours=8))
    channel = fake_channel()
    channel.send.side_effect = discord.DiscordException("Missing Access")

    assert asyncio.run(post_due_reminders(fake_client(channel), service, SUNDAY_6PM)) == 0
    assert service.due_reminders(SUNDAY_6PM + timedelta(minutes=5)) == []  # marked, so no spam


def test_hour_text():
    assert [hour_text(h) for h in (0, 9, 12, 18, 23)] == ["12am", "9am", "12pm", "6pm", "11pm"]


def test_timezone_autocomplete():
    choices = asyncio.run(timezone_autocomplete(MagicMock(), "new york"))
    assert [c.value for c in choices] == ["America/New_York"]


def test_help_lists_each_reminder_subcommand(chat):
    text = chat.run("help").text
    assert "/reminders on" in text and "/reminders off" in text and "/reminders status" in text


def test_turning_on_where_the_bot_cannot_post_explains_why(chat, service):
    chat.run("join")
    interaction = chat.interaction()
    interaction.app_permissions = discord.Permissions(view_channel=True, send_messages=False)
    command = chat.bot.tree.get_command("reminders").get_command("on")

    asyncio.run(command.callback(interaction, day="sunday", hour=18))

    reply = interaction.response.send_message.call_args
    assert "not allowed to post in this channel" in reply.args[0]
    assert reply.kwargs["ephemeral"] is True
    assert service.reminder(service.group_for_server(interaction.guild_id)) is None  # nothing saved


def test_can_post_checks_the_right_permission_for_threads():
    from bot.commands.reminders import can_post_here

    interaction = MagicMock()
    interaction.channel = MagicMock(spec=discord.Thread)
    interaction.app_permissions = discord.Permissions(view_channel=True, send_messages=True)
    assert not can_post_here(interaction)  # threads need "send messages in threads"
    interaction.app_permissions = discord.Permissions(view_channel=True, send_messages_in_threads=True)
    assert can_post_here(interaction)
