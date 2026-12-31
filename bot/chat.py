"""@mentions: reading a message to the bot and replying like a person would.

The bot only sees messages that mention it (or reply to it): Discord shares
those with every bot, so no special permission is needed. The words are
understood by core/chat.py and acted on by services/chat.py; this file only
pulls the text out of the message and turns the result into a reply.
"""

import asyncio
from collections.abc import Sequence
import itertools
import logging
import re

import discord
from discord.utils import escape_markdown

from bot import formatting
from bot.formatting import describe_split, fit_message, item_name, price_text
from core.chat import AddItems, Help, Join, PaidBack, RecordPayment, RemoveItems, ShowBalances, ShowList
from core.money import format_cents
from services.chat import (
    AnsweredThen,
    BalancesShown,
    ChatResult,
    ChatService,
    ConfirmAddWithPrice,
    ConfirmGuess,
    ConfirmPayback,
    ConfirmPayment,
    Declined,
    ItemsAdded,
    ItemSummary,
    ItemRenamed,
    ItemsRemoved,
    ItemUpdated,
    Joined,
    ListShown,
    NeedAnswer,
    NeedItems,
    NeedPrices,
    NextToPay,
    PaybackRecorded,
    PaymentRecorded,
    PriceSet,
    Problem,
    QuestionAnswered,
    SplitChanged,
    Understood,
)
from ai.ollama import OllamaReader
from core.errors import GroceryError
from services.grocery import GroceryService, PaybackResult
from services.store import FindResult, StoreService

log = logging.getLogger(__name__)

SORRY = "Sorry, something went wrong on my end. Please try again in a moment."


def is_for_me(message: discord.Message, me: discord.abc.User) -> bool:
    """True if the message @mentions the bot, or its role (Discord gives each bot one)."""
    if message.author.bot or message.guild is None:
        return False  # never answer bots (no reply loops) or direct messages (no group there)
    if any(user.id == me.id for user in message.mentions):
        return True
    my_roles = getattr(message.guild.me, "roles", [])
    return any(role in my_roles and role.is_bot_managed() for role in message.role_mentions)


def text_for_me(content: str, my_id: int) -> str:
    """The message without the @mention: '<@123> add milk' -> 'add milk'."""
    without = re.sub(rf"<@!?{my_id}>|<@&\d+>", " ", content)
    return " ".join(without.split())


async def answer(
    message: discord.Message,
    me: discord.abc.User,
    chat: ChatService,
    grocery: GroceryService,
    reader: OllamaReader | None = None,
    stores: StoreService | None = None,
) -> None:
    """Reply to one message for the bot."""
    try:
        group_id = grocery.group_for_server(message.guild.id)
        words = text_for_me(message.content, me.id)
        reading = None
        if reader is not None and chat.needs_reading(group_id, message.author.id, words):
            reading = await _ask_model(reader, words, message.channel)
        result = chat.handle(group_id, message.author.id, message.author.display_name, words, reading)
        found, store_note = await _look_up(result, stores, group_id)
        hints = await _price_hints(result, stores, group_id)
        text = reply_text(result, f"@{me.display_name}", found=found, store_note=store_note, hints=hints)
    except Exception:
        log.exception("Chat message failed")
        text = SORRY
    try:
        await message.reply(fit_message(text), mention_author=False)
    except discord.HTTPException:
        # Replying needs 'Read Message History'; without it, post a plain message instead.
        await message.channel.send(fit_message(text))


PICK_A_STORE = (
    "Pick your store with `/store zip:<your zip> chain:QFC` (or Fred Meyer) and I can check prices, sales and aisles there."
)


async def _look_up(
    result: ChatResult, stores: StoreService | None, group_id: int
) -> tuple[FindResult | None, str | None]:
    """For a question about what a store has or charges: look the item up at the group's store.
    Returns what was found, or a note saying why there's no store info."""
    if not isinstance(result, QuestionAnswered) or result.topic not in ("store", "price") or not result.item_name:
        return None, None
    if stores is None or not stores.connected:
        return None, NO_STORE_YET
    shop = stores.store_for(group_id)  # database: stays on this thread
    if shop is None:
        return None, PICK_A_STORE
    try:
        return await asyncio.to_thread(stores.find_at, shop, result.item_name), None
    except GroceryError as error:  # Kroger is down, the key stopped working...
        return None, str(error)


MAX_HINTS = 5  # a long /add list shouldn't mean a long wait


async def _price_hints(result: ChatResult, stores: StoreService | None, group_id: int) -> list[FindResult]:
    """For items just added (or changed) without a price: the best match at the group's store, if one is picked."""
    if isinstance(result, ItemsAdded):
        names = [summary.item.name for summary in result.items if summary.item.price_cents is None]
    elif isinstance(result, ItemUpdated) and result.changed and result.item.item.price_cents is None:
        names = [result.item.item.name]
    else:
        return []
    if not names or stores is None or not stores.connected:
        return []
    shop = stores.store_for(group_id)  # database: stays on this thread
    if shop is None:
        return []

    async def look_up(name: str) -> FindResult | None:
        try:
            return await asyncio.to_thread(stores.find_at, shop, name, 1)
        except GroceryError as error:  # a hint is extra: never let it spoil the reply
            log.warning("Skipped the store price hint for %r: %s", name, error)
            return None

    # All at once, not one after another: 4 items take as long as 1.
    found = await asyncio.gather(*(look_up(name) for name in names[:MAX_HINTS]))
    return [result for result in found if result is not None]


async def _ask_model(reader: OllamaReader, words: str, channel: discord.abc.Messageable) -> dict | None:
    """Ask the AI model in a separate thread (so the bot keeps answering others meanwhile),
    showing "Grocery Bot is typing..." while it thinks."""
    try:
        async with channel.typing():
            return await asyncio.to_thread(reader.read, words)
    except discord.HTTPException:  # not allowed to show typing: just ask
        return await asyncio.to_thread(reader.read, words)


# --- Replies ---


def summary_line(summary: ItemSummary) -> str:
    """The facts that are always repeated back: item, price, who shares it, each share.
    'Lactaid 2% milk · $4.99 · split among everyone: Jackson $1.67, Sam $1.66, Alex $1.66'"""
    item, people = summary.item, summary.people
    line = f"**{item_name(item)}** `#{item.id}` · {price_text(item, summary.last_price)} · split among {describe_split(item, people)}"
    if summary.shares:
        shares = ", ".join(
            f"{formatting.name(people[person_id])} {format_cents(cents)}"
            for person_id, cents in summary.shares.items()
            if person_id in people
        )
        line += f": {shares}"
    return line


def describe(intent: object) -> str:
    """What the bot would do, for 'Are you asking me to ...?'"""
    if isinstance(intent, AddItems):
        listed = " and ".join(f"**{name}**" for name in intent.names)
        price = f" for {format_cents(intent.price_cents)}" if intent.price_cents is not None else ""
        return f"add {listed}{price} to the list"
    if isinstance(intent, RemoveItems):
        return "take " + " and ".join(f"**{name}**" for name in intent.names) + " off the list"
    if isinstance(intent, ShowList):
        return "show the shopping list"
    if isinstance(intent, ShowBalances):
        return "show who owes what"
    if isinstance(intent, RecordPayment):
        return "record that you paid for the list"
    if isinstance(intent, Join):
        return "add you to the group"
    if isinstance(intent, Help):
        return "show what I can do"
    if isinstance(intent, PaidBack):
        amount = f" {format_cents(intent.amount_cents)}" if intent.amount_cents else ""
        return f"record that you paid **{escape_markdown(intent.person)}** back{amount}"
    return "do that"


def help_text(me: str) -> str:
    return "\n".join([
        f"Just @ me and say it in your own words. For example:",
        f"• `{me} add milk`: I'll ask which kind, the price, and who it's for",
        f"• `{me} add eggs for 3.50, just for me`",
        f"• `{me} milk is 4.99` · `{me} the chips are for me and Sam`",
        f"• `{me} take the bread off` · `{me} what's on the list?`",
        f"• `{me} who owes what?` · `{me} I paid` · `{me} count me in`",
        "You can also reply to my messages instead of @-ing me. Slash commands (`/help`) still work too.",
    ])


def reply_text(
    result: ChatResult,
    me: str = "@Grocery Bot",
    *,
    found: FindResult | None = None,
    store_note: str | None = None,
    hints: Sequence[FindResult] = (),
) -> str:
    """Turn a chat result into the bot's reply. `found` is what the group's store has, for questions;
    `hints` are store prices for items that don't have one yet."""
    text = _reply_text(result, me, found, store_note)
    extra = formatting.price_hints(hints)
    return f"{text}\n{extra}" if extra else text


def _reply_text(result: ChatResult, me: str, found: FindResult | None, store_note: str | None) -> str:
    if isinstance(result, ItemsAdded):
        return _added(result, me)
    if isinstance(result, ItemUpdated):
        lead = "Got it! Updated" if result.changed else "Okay, leaving it as is"
        return f"{lead}: {summary_line(result.item)}"
    if isinstance(result, ItemRenamed):
        return f"Renamed **{escape_markdown(result.old_name)}**: {summary_line(result.item)}"
    if isinstance(result, PriceSet):
        return f"Price set: {summary_line(result.item)}"
    if isinstance(result, SplitChanged):
        return f"Split changed: {summary_line(result.item)}"
    if isinstance(result, ItemsRemoved):
        removed = ", ".join(
            f"**{item_name(item)}**" + (f" ({format_cents(item.price_cents)})" if item.price_cents is not None else "")
            for item in result.items
        )
        return f"Removed {removed} from the list."
    if isinstance(result, ListShown):
        return formatting.shopping_list(result.shopping)
    if isinstance(result, BalancesShown):
        return formatting.balances(result.report, result.viewer)
    if isinstance(result, ConfirmPayment):
        things = "1 item" if result.item_count == 1 else f"{result.item_count} items"
        return (
            f"Just to check: you paid for the whole list ({things}, **{format_cents(result.total_cents)}** total)? "
            "Everyone's share will be added to what they owe you. Say **yes** or **no**."
        )
    if isinstance(result, PaymentRecorded):
        return formatting.paid(result.report)
    if isinstance(result, ConfirmGuess):
        return f"Sorry, I'm not sure I understand. Are you asking me to {describe(result.guess)}? Say **yes** or **no**."
    if isinstance(result, ConfirmAddWithPrice):
        return (
            f"**{result.name}** isn't on the list. Want me to add it for **{format_cents(result.price_cents)}**? "
            "Say **yes** or **no**."
        )
    if isinstance(result, Joined):
        return formatting.joined(result.result)
    if isinstance(result, Declined):
        return "Okay, I won't."
    if isinstance(result, NeedAnswer):
        return (
            f"Sorry, I didn't catch that. For **{escape_markdown(result.item_name)}**, tell me the kind, the price or "
            f"who shares it (like `{example_answer(result.item_name)}`), or say **skip**."
        )
    if isinstance(result, Problem):
        return result.message
    if isinstance(result, QuestionAnswered):
        return _question_reply(result, found, store_note)
    if isinstance(result, NeedPrices):
        listed = ", ".join(f"**{escape_markdown(name)}**" for name in result.names)
        return (
            f"Almost! I need a price for {listed} before I can record it. "
            f"How much was **{escape_markdown(result.asking)}**? (Say **skip** to stop.)"
        )
    if isinstance(result, AnsweredThen):
        return f"Got it: {summary_line(result.item)}\n{reply_text(result.then, me)}"
    if isinstance(result, ConfirmPayback):
        who = f"**{escape_markdown(result.person)}**"
        what = f"**{format_cents(result.amount_cents)}**" if result.amount_cents else "everything you owe them"
        return f"Just to check: you paid {who} back {what}? Say **yes** or **no**."
    if isinstance(result, PaybackRecorded):
        if isinstance(result.result, PaybackResult):
            return formatting.paid_back(result.result, result.actor)
        return formatting.settled(result.result, result.actor)
    if isinstance(result, NextToPay):
        if result.person is None:
            return "Everyone's square right now, so anyone can shop next!"
        return (
            f"**{formatting.name(result.person)}** owes the most right now ({format_cents(result.owes_cents)}), "
            "so it makes sense for them to pay next. That evens things out."
        )
    if isinstance(result, NeedItems):
        what = f"for {escape_markdown(result.topic)}" if result.topic else "on the list"
        return f"Sure! What do you need {what}? List them like `tortillas, ground beef, salsa`."
    if isinstance(result, Understood):
        if result.kind == "greeting":
            return f"Hi {result.name}! What do you need? Try `{me} add milk` or `{me} what's on the list?`"
        if result.kind == "thanks":
            return f"Anytime, {result.name}!"
        if result.kind == "help":
            return help_text(me)
        if result.kind in SMALL_TALK:
            return SMALL_TALK[result.kind](result.name, me)
        return (
            "Sorry, I don't understand that one. I can add or remove items, set prices and who shares them, "
            "show the list, and keep track of who owes whom. Say **help** for examples."
        )
    raise AssertionError(f"Unhandled chat result: {result}")


JOKE_LINES = [
    "Why did the tomato blush? It saw the salad dressing. 🍅",
    "What do you call a sad strawberry? A blueberry. 🫐",
    "Why did the banana go to the doctor? It wasn't peeling well. 🍌",
    "I told my roommate a joke about the grocery bill. They still owe me the punchline. 💸",
    "Why don't eggs tell jokes? They'd crack each other up. 🥚",
]
JOKES = itertools.cycle(JOKE_LINES)  # a different one each time

SMALL_TALK = {
    "who": lambda name, me: (
        f"I'm {me.lstrip('@')}! I keep your shared grocery list, split the costs to the cent and remember "
        "who owes whom. Just @ me and tell me what you need."
    ),
    "how": lambda name, me: "Doing great, thanks for asking! Need anything from the store?",
    "joke": lambda name, me: next(JOKES),
    "laugh": lambda name, me: "😄 Anything I can add to the list?",
    "bye": lambda name, me: f"See you, {name}! 👋",
    "shopping": lambda name, me: (
        f"Sounds good, {name}! When you're back, tell me **I paid** and I'll split it. "
        "If something cost more or less, tell me like `milk was 3.79` first."
    ),
    "rude": lambda name, me: "Sorry about that! Tell me what went wrong and I'll try again, or say **help** for examples.",
}

# An example answer that fits the item: "Folgers, 8.99, just me" for coffee.
EXAMPLE_KIND = {
    "milk": "Lactaid 2%", "coffee": "Folgers", "bread": "whole wheat", "eggs": "large brown", "cheese": "cheddar",
    "yogurt": "Greek", "chips": "Lay's", "cereal": "Cheerios", "rice": "jasmine", "pasta": "penne", "juice": "Tropicana",
}


def example_answer(item: str) -> str:
    plain = re.sub(r"\s*\([^)]*\)$", "", item).lower()
    kind = next((example for word, example in EXAMPLE_KIND.items() if word in plain.split()), "store brand")
    return f"{kind}, 4.99, everyone"


NO_STORE_YET = (
    "I can't check what stores have or charge (whoever runs me hasn't connected a store yet), "
    "so for now I go by what you tell me."
)


def _question_reply(result: QuestionAnswered, found: FindResult | None = None, store_note: str | None = None) -> str:
    """Answer a question with what we know: the list, last time's price, and the group's store if connected."""
    store_text = formatting.found(found) if found is not None else (store_note or NO_STORE_YET)
    lines = []
    if result.updated and result.item:
        lines.append(f"Got it: {summary_line(result.item)}")
    name = f"**{escape_markdown(result.item_name)}**" if result.item_name else None
    on_list_price = result.item.item.price_cents if result.item else None
    if result.topic == "store":
        lines.append(store_text)
    elif result.topic == "price" and name is None:
        lines.append("Which item do you mean? Ask like `how much is milk?`")
    elif result.topic == "price" and on_list_price is not None:
        lines.append(f"{name} is on the list at **{format_cents(on_list_price)}**.")
        if found is not None:
            lines.append(store_text)
    elif result.topic == "price" and result.last_price is not None:
        again = " Say **same** to use that price again." if result.still_asking else ""
        lines.append(f"Last time {name} was **{format_cents(result.last_price)}**.{again}")
        if found is not None:
            lines.append(store_text)
    elif result.topic == "price" and found is not None:
        lines.append(store_text)
    elif result.topic == "price":
        lines.append(f"I don't know what {name} costs yet: nobody has bought it through me before. {store_text}")
    else:
        lines.append("Sorry, I can't answer that one.")
    if result.still_asking and result.item:
        if result.item.item.price_cents is None:
            lines.append(f"How much is {item_name(result.item.item)}? Or say **skip**.")
        else:
            lines.append("Anything else, like the brand or who it's for? Or say **skip**.")
    return "\n".join(lines)


def _added(result: ItemsAdded, me: str) -> str:
    if len(result.items) > 1:
        lines = [f"Added {len(result.items)} items:"] + [f"• {summary_line(summary)}" for summary in result.items]
        lines.append(f"Add prices any time, like `{me} {result.items[0].item.name} is 4.99`.")
        return "\n".join(lines)
    summary = result.items[0]
    lines = [f"Added {summary_line(summary)}"]
    questions = []
    if result.ask_kind:
        plain = re.sub(r"\s*\([^)]*\)$", "", summary.item.name)  # "milk", not "milk (2 gallons)"
        questions.append(f"Which brand or kind of {escape_markdown(plain)} would you like?")
    if result.ask_price:
        last = f" Last time it was {format_cents(summary.last_price)}: say **same** to reuse it." if summary.last_price else ""
        questions.append(f"How much is it?{last}")
    if result.ask_split:
        questions.append("How should we split it? (everyone, just me, me and Sam...)")
    if questions:
        lines += [f"• {question}" for question in questions]
        lines.append(f"Reply here in one message, like `{example_answer(summary.item.name)}`, or say **skip**.")
    return "\n".join(lines)
