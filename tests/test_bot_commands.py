"""Tests for the Discord commands, run through a fake chat (no network needed).

These check what users actually see: the reply text and whether it's private.
The rules themselves are tested in the core and service tests.
"""

import asyncio

from discord import app_commands

from conftest import JACKSON, SAM, make_bot


def test_every_command_is_valid_for_discord(service):
    """Builds the exact data sent to Discord on sync; bad names or options would fail here."""
    bot = make_bot(service)
    for command in bot.tree.get_commands():
        payload = command.to_dict(bot.tree)
        assert payload["name"] and len(payload["description"]) <= 100


def test_ping(chat):
    assert chat.run("ping").text == "pong"


# --- Joining ---


def test_join_and_join_twice(chat):
    assert chat.run("join").text == "Welcome, Jackson! The group now has 1 person."

    again = chat.run("join")

    assert again.text == "You're already in the group."
    assert again.private  # errors are only shown to the person who made them


def test_join_as_adds_a_pretend_roommate(chat):
    chat.run("join")

    reply = chat.run("join-as", name="Sam")

    assert reply.text == "Added pretend roommate Sam (test mode). The group now has 2 people."
    assert not reply.private


def test_join_as_does_not_exist_when_test_mode_is_off(service):
    assert make_bot(service, test_commands=False).tree.get_command("join-as") is None


def test_late_joiner_announcement(chat):
    chat.run("join")
    chat.run("add", item="milk, bread")

    reply = chat.run("join", user=SAM)

    assert "Sam is now part of the split for: **milk**, **bread**" in reply.text
    assert "`/exclude milk Sam`" in reply.text


# --- The list ---


def test_commands_need_join_first(chat):
    reply = chat.run("add", item="milk")

    assert reply.text == "You're not in the group yet. Use /join first."
    assert reply.private


def test_add_and_list(chat):
    chat.run("join")
    chat.run("join-as", name="Sam")

    assert chat.run("add", item="milk", price="$3.99").text == (
        "Added **milk** ($3.99) `#1`, split among everyone."
    )
    assert chat.run("add", item="chips", split="me").text == (
        "Added **chips** `#2`, split among Jackson only."
    )

    listing = chat.run("list").text

    assert "`#1` **milk** · $3.99 · everyone" in listing
    assert "`#2` **chips** · no price yet · Jackson only" in listing
    assert "Total so far: **$3.99** · 1 item still needs a price" in listing


def test_add_several_items(chat):
    chat.run("join")

    reply = chat.run("add", item="milk, eggs, bread")

    assert reply.text == "Added 3 items: **milk**, **eggs**, **bread**. Each is split among everyone."


def test_add_split_with_names(chat):
    chat.run("join")
    chat.run("join-as", name="Sam")
    chat.run("join-as", name="Alex")

    reply = chat.run("add", item="pizza", split="Sam, alex")

    assert reply.text == "Added **pizza** `#1`, split among Sam and Alex."


def test_bad_price_gets_a_helpful_private_error(chat):
    chat.run("join")

    reply = chat.run("add", item="milk", price="cheap")

    assert reply.text == "'cheap' isn't a price I understand. Try something like 4.29 or $4.29."
    assert reply.private


def test_price_remove_exclude_split(chat):
    chat.run("join")
    chat.run("join-as", name="Sam")
    chat.run("add", item="milk")

    assert chat.run("price", item="milk", amount="3.99").text == "**milk** is now $3.99."
    assert chat.run("exclude", item="#1", person="Sam").text == (
        "Left Sam out of **milk**. It's now split among Jackson only."
    )
    assert chat.run("split", item="milk", who="everyone").text == "**milk** is now split among everyone."
    assert chat.run("remove", item="milk").text == "Removed **milk** from the list."
    assert chat.run("list").text == "The list is empty. Add something with `/add milk`."


def test_missing_item_message(chat):
    chat.run("join")

    reply = chat.run("price", item="milk", amount="3.99")

    assert reply.text == "There's no milk on the list. See what's there with /list."


def test_unexpected_errors_get_a_generic_apology(chat, monkeypatch):
    chat.run("join")

    def broken(*args, **kwargs):
        raise RuntimeError("database on fire")

    monkeypatch.setattr("services.grocery.GroceryService.shopping_list", broken)

    reply = chat.run("list")

    assert reply.text.startswith("Sorry, something went wrong on my end.")
    assert "database on fire" not in reply.text  # internal details stay in the console
    assert reply.private


# --- Autocomplete ---


def test_item_autocomplete_shows_numbers_and_who_shares(chat):
    from bot.commands.common import item_autocomplete

    chat.run("join")
    chat.run("add", item="chips", split="me")
    chat.run("join", user=SAM)
    chat.run("add", item="chips", split="me", user=SAM)

    suggest = item_autocomplete(chat.service)
    choices = asyncio.run(suggest(chat.interaction(JACKSON), "chi"))

    assert [(choice.name, choice.value) for choice in choices] == [
        ("#1 chips (Jackson only)", "#1"),
        ("#2 chips (Sam only)", "#2"),
    ]


# --- Paying ---


def _jackson_sam_alex_with_milk(chat):
    chat.run("join")
    chat.run("join-as", name="Sam")
    chat.run("join-as", name="Alex")
    chat.run("add", item="milk", price="10")


def test_paid_by_someone_else_shows_who_owes_what(chat):
    _jackson_sam_alex_with_milk(chat)

    reply = chat.run("paid", by="Sam")

    assert reply.text.splitlines()[:4] == [
        "🧾 **Sam paid $10.00** for 1 item. The list is now empty.",
        "• Jackson owes Sam **$3.34**",
        "• Alex owes Sam **$3.33**",
        "Sam's own share was $3.33.",
    ]
    assert chat.run("list").text == "The list is empty. Add something with `/add milk`."


def test_paid_refuses_unpriced_items(chat):
    chat.run("join")
    chat.run("add", item="milk")

    reply = chat.run("paid")

    assert reply.text == "Milk has no price yet. Use `/price milk 3.99`."
    assert reply.private


def test_trip_breakdown(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")

    lines = chat.run("trip").text.splitlines()

    assert lines[0].startswith("🧾 **Last trip:** Sam paid **$10.00** on ")
    assert lines[1] == "`#1` **milk** · $10.00 · Jackson $3.34, Sam $3.33, Alex $3.33"
    assert lines[2] == "**Each person's share:** Jackson $3.34 · Sam $3.33 · Alex $3.33"
    assert lines[3] == "**Owed to Sam:** Jackson $3.34 · Alex $3.33"


def test_undo_paid(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid")

    reply = chat.run("undo-paid")

    assert reply.text == "↩️ Undid Jackson's $10.00 payment. 1 item is back on the list and its debts are gone."
    assert "**milk**" in chat.run("list").text


# --- Balances ---


def test_balance_and_settle(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")

    assert chat.run("balance").text.splitlines()[:4] == [
        "💰 **Who owes whom**",
        "• Jackson owes Sam **$3.34**",
        "• Alex owes Sam **$3.33**",
        "**You:** you owe **$3.34**.",
    ]
    assert chat.run("settle", person="Sam").text == "✅ Settled up: Jackson paid Sam back $3.34."
    assert "Jackson" not in chat.run("balance").text


def test_settle_when_square_is_a_private_note(chat):
    chat.run("join")
    chat.run("join-as", name="Sam")

    reply = chat.run("settle", person="Sam")

    assert reply.text == "You and Sam are already square. Nothing to settle."
    assert reply.private


def test_everyone_square(chat):
    chat.run("join")

    assert chat.run("balance").text == "✅ Everyone's square. Nobody owes anything."


# --- Help ---


def test_help_lists_every_command_privately(chat):
    reply = chat.run("help")

    assert reply.private
    runnable = [c for c in chat.bot.tree.walk_commands() if not isinstance(c, app_commands.Group)]
    assert len(runnable) > len(chat.bot.tree.get_commands())  # subcommands are counted
    for command in runnable:
        assert f"`/{command.qualified_name}`" in reply.text
    assert len(reply.text) <= 2000


def test_every_spec_command_exists(chat):
    """Spec section 3's command table, plus /join-as in test mode."""
    spec_commands = {"join", "add", "price", "remove", "list", "paid", "trip", "balance", "settle", "help", "join-as"}
    registered = {command.name for command in chat.bot.tree.get_commands()}
    assert spec_commands <= registered


def test_balance_shows_your_own_totals(chat):
    chat.run("join")
    chat.run("join", user=SAM)
    chat.run("add", item="milk", price="10")

    chat.run("paid", user=SAM)

    assert "**You:** you owe **$5.00**." in chat.run("balance").text
    assert "**You:** you're owed **$5.00**." in chat.run("balance", user=SAM).text


def test_history(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")
    chat.run("settle", person="Sam")

    lines = chat.run("history").text.splitlines()

    assert lines[0] == "📜 **Recent trips** (newest first)"
    assert lines[1].endswith("Sam paid **$10.00** · 1 item · $3.33 still owed")


# --- Leaving ---


def test_leave_and_come_back(chat):
    chat.run("join")
    chat.run("join", user=SAM)
    chat.run("add", item="milk")

    assert chat.run("leave", user=SAM).text == (
        "👋 Sam left the group. Past trips still show their name. "
        "They're no longer part of the split for: **milk**. They can come back any time with `/join`."
    )
    assert "Sam is now part of the split for: **milk**" in chat.run("join", user=SAM).text


def test_leave_while_owing_is_refused_privately(chat):
    chat.run("join")
    chat.run("join", user=SAM)
    chat.run("add", item="milk", price="4")
    chat.run("paid", user=SAM)

    reply = chat.run("leave")

    assert reply.text.startswith("You still owe or are owed money.")
    assert reply.private


# --- Partial paybacks ---


def test_payback_part_then_the_rest(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")  # Jackson owes Sam $3.34

    assert chat.run("payback", person="Sam", amount="2").text == (
        "💸 Jackson paid Sam back $2.00. Still owed: **$1.34**."
    )
    assert "• Jackson owes Sam **$1.34**" in chat.run("balance").text
    assert chat.run("payback", person="Sam", amount="1.34").text == (
        "💸 Jackson paid Sam back $1.34. You're all square now ✅"
    )


def test_payback_too_much_is_refused_privately(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")

    reply = chat.run("payback", person="Sam", amount="50")

    assert reply.text == "You only owe Sam $3.34. If you paid it all, use /settle Sam."
    assert reply.private


# --- Price memory and /repeat ---


def test_price_memory_and_repeat(chat):
    chat.run("join")
    chat.run("add", item="milk", price="3.99")
    chat.run("paid")

    assert chat.run("add", item="milk").text == (
        "Added **milk** `#2`, split among everyone. "
        "Last time it was $3.99: `/price milk last` to reuse it."
    )
    assert "no price yet (last time $3.99)" in chat.run("list").text
    assert chat.run("price", item="milk", amount="last").text == "**milk** is now $3.99."


def test_repeat_command(chat):
    chat.run("join")
    chat.run("add", item="milk, eggs")
    chat.run("price", item="milk", amount="3")
    chat.run("price", item="eggs", amount="4")
    chat.run("paid")

    reply = chat.run("repeat")

    assert reply.text.startswith("🔁 Put 2 items from the last trip back on the list: **milk**, **eggs**.")
    assert "last time $3.00" in chat.run("list").text


# --- Stats and export ---


def test_stats_command(chat):
    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")

    lines = chat.run("stats", period="all").text.splitlines()

    assert lines[0] == "📊 **Spending all time:** $10.00 over 1 trip"
    assert lines[1] == "**Paid at the store:** Sam $10.00"
    assert lines[2] == "**Each person's share:** Jackson $3.34 · Sam $3.33 · Alex $3.33"
    assert lines[3] == "**Top items:** milk $10.00"


def test_stats_with_nothing_yet(chat):
    chat.run("join")
    assert chat.run("stats", period="all").text == "📊 No trips yet."


def test_export_sends_a_csv_privately(chat):
    import csv
    import io

    _jackson_sam_alex_with_milk(chat)
    chat.run("paid", by="Sam")

    reply = chat.run("export")

    assert reply.private
    assert "your 1 trip," in reply.text
    assert reply.file.filename == "grocery-trips.csv"
    rows = list(csv.DictReader(io.StringIO(reply.file.fp.read().decode("utf-8"))))
    assert [(row["person"], row["share"]) for row in rows] == [
        ("Jackson", "3.34"), ("Sam", "3.33"), ("Alex", "3.33")
    ]
    assert {row["paid_by"] for row in rows} == {"Sam"}


def test_leave_as_only_for_pretend_roommates(chat, service):
    chat.run("join")
    chat.run("join-as", name="Sam")

    assert chat.run("leave-as", name="Sam").text.startswith("👋 Sam left the group.")
    refused = chat.run("leave-as", name="Jackson")
    assert refused.text == "/leave-as only works on pretend roommates. Real members use /leave."
    assert refused.private
    assert make_bot(service, test_commands=False).tree.get_command("leave-as") is None


def test_dates_are_discord_timestamps_so_everyone_sees_their_own_timezone():
    from bot.formatting import local_date

    # 2026-12-21 03:00 UTC is still the evening of the 20th in the US.
    assert local_date("2026-12-21T03:00:00Z") == "<t:1797822000:d>"
    assert local_date("2026-12-21T03:00:00Z", "D") == "<t:1797822000:D>"
    assert local_date("not a date") == "not a date"  # unreadable: shown as-is (first 10 chars)


def test_adding_something_already_listed_gives_a_heads_up(chat):
    chat.run("join")
    first = chat.run("add", item="milk")
    assert "Already on the list" not in first.text

    again = chat.run("add", item="Milk")
    assert "Already on the list: **Milk** `#1` (everyone)" in again.text
    assert "`/remove` the new one" in again.text

    several = chat.run("add", item="eggs, eggs")  # two new ones: no heads-up about each other
    assert "Already on the list" not in several.text


def test_repeat_also_mentions_items_already_on_the_list(chat):
    chat.run("join")
    chat.run("add", item="milk", price="3")
    chat.run("paid")
    chat.run("add", item="milk")

    reply = chat.run("repeat")
    assert "Already on the list: **milk** `#2`" in reply.text
