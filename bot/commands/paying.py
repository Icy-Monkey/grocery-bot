"""Paying for groceries: /paid, /trip, /history, /stats, /export, /undo-paid."""

import io
from typing import Literal

import discord
from discord import app_commands

from bot import formatting
from bot.exports import trips_csv
from bot.commands.common import group_and_member, person_autocomplete, send
from bot.parsing import parse_person
from services.grocery import GroceryService


def register(tree: app_commands.CommandTree, service: GroceryService) -> None:
    suggest_people = person_autocomplete(service)

    @tree.command(name="paid", description="Record that you bought everything on the list")
    @app_commands.guild_only()
    @app_commands.describe(by="Who paid, if not you (a name or @mention)")
    @app_commands.autocomplete(by=suggest_people)
    async def paid(interaction: discord.Interaction, by: str | None = None) -> None:
        group, actor = group_and_member(service, interaction)
        payer = service.resolve_person(group, parse_person(by, interaction.user.id)) if by else actor
        await send(interaction, formatting.paid(service.record_payment(group, payer)))

    @tree.command(name="trip", description="Show the breakdown of the last purchase")
    @app_commands.guild_only()
    async def trip(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        await send(interaction, formatting.trip_details(service.last_trip(group)))

    @tree.command(name="history", description="Show recent trips and what's still owed for each")
    @app_commands.guild_only()
    async def history(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        await send(interaction, formatting.history(service.history(group)))

    @tree.command(name="stats", description="Spending totals: who paid, who it was for, top items")
    @app_commands.guild_only()
    @app_commands.describe(period="This month (default) or all time")
    async def stats(interaction: discord.Interaction, period: Literal["month", "all"] = "month") -> None:
        group, _ = group_and_member(service, interaction)
        await send(interaction, formatting.stats(service.stats(group, this_month=period == "month")))

    @tree.command(name="export", description="Download every trip as a spreadsheet (CSV) file")
    @app_commands.guild_only()
    async def export(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        reports = service.all_trip_reports(group)
        if not reports:
            await send(interaction, "No trips yet, so there's nothing to export.", private=True)
            return
        file = discord.File(io.BytesIO(trips_csv(reports)), filename="grocery-trips.csv")
        await send(interaction, f"Here are all {len(reports)} trips, one row per person per item.",
                   private=True, file=file)

    @tree.command(name="undo-paid", description="Undo the last /paid and put its items back on the list")
    @app_commands.guild_only()
    async def undo_paid(interaction: discord.Interaction) -> None:
        group, _ = group_and_member(service, interaction)
        await send(interaction, formatting.undone(service.undo_last_payment(group)))
