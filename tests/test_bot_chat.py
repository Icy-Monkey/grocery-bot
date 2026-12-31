"""Tests for @mentioning the bot (bot/chat.py), with fake Discord messages."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot.chat import JOKE_LINES

from tests.conftest import JACKSON, SAM, SERVER_ID, FakeUser, make_bot

BOT_ID = 999


class Room:
    """A pretend server channel: say() sends a message, the result is the bot's reply (or None)."""

    def __init__(self, service) -> None:
        self.bot = make_bot(service)
        self.me = MagicMock(id=BOT_ID, display_name="Grocery Bot")
        self.bot._connection.user = self.me  # who the bot is logged in as

    def message(self, content: str, user: FakeUser = JACKSON, mentioned: bool = True, from_bot: bool = False):
        message = MagicMock()
        message.content = content
        message.author.id = user.account_id
        message.author.display_name = user.display_name
        message.author.bot = from_bot
        message.guild.id = SERVER_ID
        message.mentions = [self.me] if mentioned else []
        message.role_mentions = []
        message.reply = AsyncMock()
        message.channel.send = AsyncMock()
        return message

    def say(self, content: str, user: FakeUser = JACKSON, **options) -> str | None:
        message = self.message(content, user, **options)
        asyncio.run(self.bot.on_message(message))
        if not message.reply.await_count:
            return None
        assert message.reply.call_args.kwargs == {"mention_author": False}  # don't ping them back
        return message.reply.call_args.args[0]


@pytest.fixture
def room(service):
    room = Room(service)
    room.say(f"<@{BOT_ID}> count me in")
    room.say(f"<@{BOT_ID}> count me in", user=SAM)
    return room


def test_the_example_from_the_request(room):
    reply = room.say(f"<@{BOT_ID}> can u add milk into the cart")
    assert "Added **milk**" in reply and "no price yet" in reply and "split among everyone" in reply
    assert "Which brand or kind of milk" in reply and "How much" in reply and "split" in reply

    reply = room.say("Lactaid 2%, 4.99, everyone")  # a reply to the bot counts as a mention
    assert reply.startswith("Got it! Updated: **Lactaid 2% milk**")
    assert "$4.99" in reply and "split among everyone" in reply
    assert "Jackson $2.50, Sam $2.49" in reply  # each share is repeated; the extra cent goes to who added it


def test_everything_at_once_repeats_item_price_and_shares(room):
    reply = room.say(f"<@{BOT_ID}> add eggs for 3.50 just for me")
    assert "**eggs**" in reply and "$3.50" in reply and "Jackson only: Jackson $3.50" in reply
    assert "?" not in reply  # nothing left to ask


def test_unclear_message_asks_are_you_asking_me_to(room):
    reply = room.say(f"<@{BOT_ID}> paper towels")
    assert "Are you asking me to add **paper towels** to the list?" in reply
    assert "Added **paper towels**" in room.say(f"<@{BOT_ID}> yes")


def test_nonsense_says_i_dont_understand_with_examples(room):
    reply = room.say(f"<@{BOT_ID}> what's the weather like")
    assert reply.startswith("Sorry, I don't understand") and "**help**" in reply and len(reply) < 250


def test_paying_asks_first(room):
    room.say(f"<@{BOT_ID}> add milk for 4.00 split evenly")
    assert "**$4.00** total" in room.say(f"<@{BOT_ID}> I paid")
    reply = room.say("yes")
    assert "$4.00" in reply


def test_list_and_balances(room):
    room.say(f"<@{BOT_ID}> add milk for 4.00 split evenly")
    assert "milk" in room.say(f"<@{BOT_ID}> what's on the list?")
    assert room.say(f"<@{BOT_ID}> who owes what") is not None


def test_role_mention_works_too(room):
    message = room.message("<@&555> add milk", mentioned=False)
    role = MagicMock()
    role.is_bot_managed.return_value = True
    message.role_mentions = [role]
    message.guild.me.roles = [role]
    asyncio.run(room.bot.on_message(message))
    assert "Added **milk**" in message.reply.call_args.args[0]


def test_ignores_messages_not_for_it_and_other_bots(room):
    assert room.say("add milk", mentioned=False) is None
    assert room.say(f"<@{BOT_ID}> add milk", from_bot=True) is None


def test_strangers_are_told_how_to_join(service):
    room = Room(service)
    reply = room.say(f"<@{BOT_ID}> add milk", user=FakeUser(4242, "Riley"))
    assert "join" in reply.lower()


def test_falls_back_to_a_plain_message_if_replying_is_not_allowed(room):
    message = room.message(f"<@{BOT_ID}> hi")
    message.reply.side_effect = discord.HTTPException(MagicMock(status=403), "Missing Permissions")
    asyncio.run(room.bot.on_message(message))
    assert message.channel.send.call_args.args[0].startswith("Hi Jackson!")


class FakeReader:
    """Stands in for OllamaReader: always gives the same answer, and counts the questions."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def read(self, words):
        self.asked.append(words)
        return self.answer


def test_the_ai_reading_is_used_when_it_helps(room):
    room.bot.reader = FakeReader({"action": "add", "items": ["oranges", "avocados"], "price": None, "split": None})
    reply = room.say(f"<@{BOT_ID}> grab some oranges and a couple avocados")
    assert "**oranges**" in reply and "**avocados**" in reply and "couple" not in reply
    assert room.bot.reader.asked == ["grab some oranges and a couple avocados"]  # the @mention is taken out


def test_the_ai_is_not_asked_about_simple_messages(room):
    room.bot.reader = FakeReader(None)
    room.say(f"<@{BOT_ID}> hi")
    room.say(f"<@{BOT_ID}> what's on the list")
    assert room.bot.reader.asked == []


def test_the_ai_being_down_just_means_word_patterns(room):
    room.bot.reader = FakeReader(None)  # what OllamaReader.read returns when Ollama isn't running
    assert "Added **milk**" in room.say(f"<@{BOT_ID}> add milk")


def test_unexpected_errors_get_a_friendly_reply(room, monkeypatch):
    monkeypatch.setattr(room.bot.chat, "handle", MagicMock(side_effect=RuntimeError("boom")))
    assert room.say(f"<@{BOT_ID}> add milk").startswith("Sorry, something went wrong")



def test_small_talk(room):
    assert "I'm Grocery Bot" in room.say(f"<@{BOT_ID}> who are you")
    first, second = room.say(f"<@{BOT_ID}> tell me a joke"), room.say(f"<@{BOT_ID}> another joke pls")
    assert first in JOKE_LINES and second in JOKE_LINES and first != second
    assert "add to the list" in room.say(f"<@{BOT_ID}> lol")


def test_the_example_fits_the_item(room):
    assert "`Folgers, 4.99, everyone`" in room.say(f"<@{BOT_ID}> add coffee")
    room.say("skip")
    assert "`store brand, 4.99, everyone`" in room.say(f"<@{BOT_ID}> add paper towels")


def test_whose_turn(room):
    assert "Everyone's square" in room.say(f"<@{BOT_ID}> who's paying this time?")
    room.say(f"<@{BOT_ID}> add pizza for 20 split evenly")
    room.say(f"<@{BOT_ID}> I paid", user=SAM)
    room.say("yes", user=SAM)
    assert room.say(f"<@{BOT_ID}> whose turn is it?").startswith("**Jackson** owes the most right now ($10.00)")


# --- Questions answered with the group's store (fake Kroger) ---

from services.store import StoreService  # noqa: E402
from tests.test_bot_store import U_VILLAGE, FakeCatalog  # noqa: E402


def test_the_screenshot_question_gets_real_store_answers(room, storage):
    room.bot.stores = StoreService(storage, FakeCatalog())
    room.bot.stores.choose_store(room.bot.service.group_for_server(SERVER_ID), U_VILLAGE)
    room.say(f"<@{BOT_ID}> can you add milk to the list")
    reply = room.say("it will be for me, and do they have one percent?")
    assert reply.startswith("Got it: **1% milk** `#1` · no price yet · split among Jackson only")
    assert "🔎 **1% milk** at QFC - University Village:" in reply
    assert "1. **QFC 1% Lowfat Milk Half Gallon** (1/2 gal): **$2.89** · Aisle 100" in reply
    assert "How much is 1% milk?" in reply  # still asks for the price you'll pay


def test_store_and_price_questions_without_a_list_item(room, storage):
    room.bot.stores = StoreService(storage, FakeCatalog())
    room.bot.stores.choose_store(room.bot.service.group_for_server(SERVER_ID), U_VILLAGE)
    assert "**$6.00** on sale (usually $6.79)" in room.say(f"<@{BOT_ID}> how much are eggs at qfc")
    assert "⚠️ out of stock" in room.say(f"<@{BOT_ID}> does qfc have lactaid?")


def test_store_questions_before_picking_a_store(room, storage):
    room.bot.stores = StoreService(storage, FakeCatalog())
    assert "/store zip:" in room.say(f"<@{BOT_ID}> do they have oat milk?")


def test_store_questions_without_a_store_connection(room):
    assert "hasn't connected a store" in room.say(f"<@{BOT_ID}> do they have oat milk?")


def _with_store(room, storage, catalog=None):
    room.bot.stores = StoreService(storage, catalog or FakeCatalog())
    room.bot.stores.choose_store(room.bot.service.group_for_server(SERVER_ID), U_VILLAGE)


def test_adding_an_item_shows_the_store_price(room, storage):
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> add 1% milk")
    assert reply.splitlines()[-2:] == [
        "💡 At QFC - University Village: **QFC 1% Lowfat Milk Half Gallon** (1/2 gal): **$2.89** · Aisle 100",
        "Say **store price** to use it.",
    ]


def test_adding_several_items_shows_one_hint_each(room, storage):
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> add 1% milk, eggs")
    assert "💡 At QFC - University Village:\n• 1% milk: **QFC 1% Lowfat Milk" in reply
    assert "• eggs: **Simple Truth Natural Large Brown Eggs** (18 ct): **$6.00** on sale" in reply


def test_no_hint_when_the_price_is_given(room, storage):
    _with_store(room, storage)
    assert "💡" not in room.say(f"<@{BOT_ID}> add milk for 3.49")


def test_no_hint_without_a_store(room, storage):
    room.bot.stores = StoreService(storage, FakeCatalog())  # connected, but no store picked
    assert "💡" not in room.say(f"<@{BOT_ID}> add milk")


def test_kroger_failing_never_spoils_adding(room, storage):
    from core.errors import StoreError

    class Down(FakeCatalog):
        def search(self, term, location_id=None, limit=10):
            raise StoreError("Couldn't search Kroger right now.")

    _with_store(room, storage, Down())
    reply = room.say(f"<@{BOT_ID}> add milk")
    assert reply.startswith("Added **milk**") and "💡" not in reply and "Couldn't" not in reply


from bot.chat import compared_items  # noqa: E402


@pytest.mark.parametrize("item, parts", [
    ("oat milk", ["oat milk"]),
    ("almond milk or oat milk", ["almond milk", "oat milk"]),
    ("2% or whole milk", ["2% milk", "whole milk"]),
    ("salted or unsalted butter", ["salted butter", "unsalted butter"]),
    ("coke or pepsi", ["coke", "pepsi"]),
    ("coke vs pepsi", ["coke", "pepsi"]),
    ("coke, pepsi or dr pepper", ["coke", "pepsi", "dr pepper"]),
    ("a, b, c or d", ["a, b, c or d"]),  # too many to compare
])
def test_compared_items(item, parts):
    assert compared_items(item) == parts


def test_compare_two_items(room, storage):
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> what's cheaper, 1% milk or lactaid?")
    assert reply.startswith("⚖️ At QFC - University Village, cheapest of each by price per amount:")
    assert "• 1% milk: **QFC 1% Lowfat Milk Half Gallon** (1/2 gal): **$2.89** · 4.5¢/fl oz" in reply
    assert "• lactaid: **Lactaid 2% Milk** (96 fl oz): **$6.99** · 7.3¢/fl oz · Aisle 100 · ⚠️ out of stock" in reply
    assert reply.endswith("**1% milk** is cheaper per amount.")


def test_store_question_without_an_item(room, storage):
    _with_store(room, storage)
    assert "Which item do you mean?" in room.say(f"<@{BOT_ID}> where is it?")


def test_store_questions_find_the_item(room, storage):
    _with_store(room, storage)
    assert "🔎 **eggs** at QFC" in room.say(f"<@{BOT_ID}> where are the eggs")
    assert "🔎 **cheapest eggs** at QFC - University Village (cheapest first" in room.say(f"<@{BOT_ID}> whats the cheapest eggs")
    assert "(on sale now)" in room.say(f"<@{BOT_ID}> any deals on eggs?")


def test_asking_about_another_chain_says_which_store_was_checked(room, storage):
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> does fred meyer have eggs?")
    assert reply.endswith("(I checked your group's store, QFC - University Village. To switch, use `/store`.)")
    assert "I checked" not in room.say(f"<@{BOT_ID}> does qfc have eggs?")


@pytest.mark.parametrize("answer", ["the cheapest ones", "cheapest", "whatever's cheapest", "the cheap ones", "cheapest they have"])
def test_answering_cheapest_keeps_the_name_and_shows_the_cheapest(room, storage, answer):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add eggs")
    reply = room.say(answer)
    assert reply.startswith("Okay, leaving it as is: **eggs** `#")
    assert "💡 Cheapest at QFC - University Village: **Simple Truth Natural Large Brown Eggs** (18 ct): **$6.00** on sale (usually $6.79) · $0.33 each" in reply


def test_skip_shows_no_hint_again(room, storage):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add eggs")
    assert "💡" not in room.say("skip")


def test_whats_on_the_list_shows_the_estimate(room, storage):
    from tests.test_bot_store import ListCatalog

    _with_store(room, storage, ListCatalog())
    room.say(f"<@{BOT_ID}> add milk")
    room.say("skip")
    reply = room.say(f"<@{BOT_ID}> what's on the list?")
    assert reply.splitlines()[-1].startswith("💡 About **$2.89** more at QFC - University Village for 1 unpriced item ")



@pytest.mark.parametrize("answer", ["store price", "use the store price", "qfc price", "use that price",
                                    "go with qfc's price", "the price you found"])
def test_store_price_answer_uses_the_price_just_shown(room, storage, answer):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add 1% milk")
    reply = room.say(answer)
    assert reply.startswith("Got it! Updated: **1% milk** `#1` · $2.89 · split among everyone")


def test_store_price_with_a_split_in_one_answer(room, storage):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add 1% milk")
    assert "· $2.89 · split among Jackson only" in room.say("store price, just me")


def test_store_price_after_asking_about_the_store(room, storage):
    """The screenshot case: the store answer offers its price too."""
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> can you add milk to the list")
    reply = room.say("it will be for me, and do they have one percent?")
    assert reply.endswith("How much is 1% milk? Or say **skip**.\nSay **store price** to use it.")
    assert room.say("store price").startswith("Got it! Updated: **1% milk** `#1` · $2.89")


def test_store_price_without_a_lookup_says_how(room):
    room.say(f"<@{BOT_ID}> add milk")
    reply = room.say("store price")
    assert "I haven't looked up milk at your store just now" in reply


def test_store_prices_are_per_person(room, storage):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add 1% milk")
    room.say("skip")
    reply = room.say(f"<@{BOT_ID}> 1% milk is the store price", user=SAM)  # Sam never saw the hint
    assert "$2.89" not in reply


def test_store_price_after_the_cheapest_ones(room, storage):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add eggs")
    reply = room.say("the cheapest ones")
    assert reply.endswith("Say **store price** to use it.")
    assert room.say("use that price").startswith("Got it! Updated: **eggs** `#1` · $6.00")  # the 18-pack on sale


def test_compare_three_items(room, storage):
    """Found by fuzzing: three choices crashed the comparison."""
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> what's cheaper, 1% milk, lactaid or eggs?")
    assert reply.count("\n• ") == 3 and "Sorry" not in reply


def test_fuzzed_comparison_message_gets_a_real_answer(room, storage):
    _with_store(room, storage)
    reply = room.say(f"<@{BOT_ID}> whats cheapest vs with versus and")
    assert "Sorry, something went wrong" not in reply


def test_store_price_after_skipping(room, storage):
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add bread")
    room.say("skip")
    reply = room.say(f"<@{BOT_ID}> store price")
    assert reply.startswith("Price set: **bread** `#1` · $2.89")  # the fake store's first plain match


def test_store_price_with_nothing_shown(room):
    assert "Which item?" in room.say(f"<@{BOT_ID}> use the store price")


def test_store_price_with_a_new_kind_waits_for_the_new_kinds_price(room, storage):
    """'lactaid 2%, store price': the price shown was for another milk, so it isn't used."""
    _with_store(room, storage)
    room.say(f"<@{BOT_ID}> add milk")
    reply = room.say("lactaid 2%, store price")
    assert reply.startswith("Got it! Updated: **lactaid 2% milk** `#1` · no price yet")
    assert "💡 At QFC - University Village: **Lactaid 2% Milk**" in reply and reply.endswith("Say **store price** to use it.")
    assert room.say("store price").startswith("Got it! Updated: **lactaid 2% milk** `#1` · $6.99")
