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
from core.store import chain_word
from bot.commands.shopping import list_estimate
from services.store import Estimate, FindResult, StoreService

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
        found, store_note = await _look_up(result, stores, group_id, words)
        hinted = await _price_hints(result, stores, group_id, cheapest=bool(_WANTS_CHEAPEST.search(words)))
        hints = [hint for _, hint in hinted]
        offered = _store_prices_shown(result, hinted, found)
        asked = result.item.item.id if isinstance(result, ItemUpdated) and _still_asking_price(result) else None
        chat.remember_store_prices(group_id, message.author.id, offered, ask_about=asked)
        estimate = await list_estimate(stores, group_id, result.shopping) if isinstance(result, ListShown) else None
        text = reply_text(result, f"@{me.display_name}", found=found, store_note=store_note, hints=hints, estimate=estimate)
        if offered and _still_asking_price(result):
            text += "\nSay **store price** to use it."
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


ASK_WHICH_ITEM = "Which item do you mean? Ask like `do they have oat milk?` or `where are the eggs?`"


async def _look_up(
    result: ChatResult, stores: StoreService | None, group_id: int, words: str = ""
) -> tuple[tuple[FindResult, ...] | None, str | None]:
    """For a question about what a store has or charges: look the item up at the group's store.
    'almond milk or oat milk' looks up both, to compare. Returns what was found, or a note
    saying why there's no store info."""
    if not isinstance(result, QuestionAnswered) or result.topic not in ("store", "price"):
        return None, None
    if stores is None or not stores.connected:
        return None, NO_STORE_YET if result.item_name or result.topic == "store" else None
    if not result.item_name:
        return None, ASK_WHICH_ITEM if result.topic == "store" else None
    shop = stores.store_for(group_id)  # database: stays on this thread
    if shop is None:
        return None, PICK_A_STORE
    names = compared_items(result.item_name)
    try:
        if len(names) > 1:  # compare by price per amount
            found = await asyncio.gather(*(asyncio.to_thread(stores.find_at, shop, name, 1, True) for name in names))
        else:
            found = [await asyncio.to_thread(stores.find_at, shop, names[0])]
    except GroceryError as error:  # Kroger is down, the key stopped working...
        return None, str(error)
    return tuple(found), other_store_note(words, shop)


def compared_items(item: str) -> list[str]:
    """'almond milk or oat milk' -> both, to compare. '2% or whole milk' -> '2% milk', 'whole milk'
    (the first borrows the shared last word). One item stays one: ['oat milk']."""
    parts = [part.strip() for part in re.split(r"\s*,\s*|\s+or\s+|\s+vs\.?\s+|\s+versus\s+", item) if part.strip()]
    if not 2 <= len(parts) <= 3:
        return [item]
    first, last = parts[0], parts[-1]
    if len(parts) == 2 and len(first.split()) == 1 and len(last.split()) > 1:
        return [f"{first} {last.split()[-1]}", last]  # "2% or whole milk"
    return parts


def other_store_note(words: str, shop) -> str | None:
    """'does fred meyer have lacroix' when the group shops at QFC: say which store was checked."""
    for name in re.findall(r"[a-z][a-z' ]+", words.lower()):
        for size in (3, 2, 1):
            tokens = name.split()
            for start in range(len(tokens) - size + 1):
                chain = chain_word(" ".join(tokens[start:start + size]))
                if chain and chain not in shop.chain.upper() and chain not in shop.name.upper():
                    return (f"(I checked your group's store, {escape_markdown(shop.short_name)}. "
                            "To switch, use `/store`.)")
    return None


MAX_HINTS = 5  # a long /add list shouldn't mean a long wait


_WANTS_CHEAPEST = re.compile(r"\b(?:cheapest|cheap|least\s+expensive)\b", re.I)


def _store_prices_shown(
    result: ChatResult, hinted: Sequence[tuple[int, FindResult]], found: Sequence[FindResult] | None
) -> dict[int, int]:
    """Item id -> the store price just shown for it, so "store price" can use it."""
    prices = {item_id: hint.products[0].best_price_cents for item_id, hint in hinted
              if hint.products and hint.products[0].best_price_cents is not None}
    if isinstance(result, QuestionAnswered) and result.still_asking and result.item and found and len(found) == 1:
        top = found[0].products[0] if found[0].products else None
        if top is not None and top.best_price_cents is not None:
            prices[result.item.item.id] = top.best_price_cents  # "do they have 1%?" while asking about the milk
    return prices


def _still_asking_price(result: ChatResult) -> bool:
    """The bot's reply asks for this item's price (so "store price" is a useful answer)."""
    if isinstance(result, ItemsAdded):
        return result.ask_price
    if isinstance(result, QuestionAnswered):
        return result.still_asking and result.item is not None and result.item.item.price_cents is None
    return isinstance(result, ItemUpdated) and result.item.item.price_cents is None


async def _price_hints(
    result: ChatResult, stores: StoreService | None, group_id: int, cheapest: bool = False
) -> list[tuple[int, FindResult]]:
    """For items just added (or changed) without a price: the best match at the group's store, if one is picked.
    After "the cheapest ones", the cheapest match by price per amount."""
    if isinstance(result, ItemsAdded):
        items = [summary.item for summary in result.items if summary.item.price_cents is None]
    elif isinstance(result, ItemUpdated) and (result.changed or cheapest) and result.item.item.price_cents is None:
        items = [result.item.item]
    else:
        return []
    if not items or stores is None or not stores.connected:
        return []
    shop = stores.store_for(group_id)  # database: stays on this thread
    if shop is None:
        return []

    async def look_up(item) -> tuple[int, FindResult] | None:
        try:
            return item.id, await asyncio.to_thread(stores.find_at, shop, item.name, 1, cheapest)
        except GroceryError as error:  # a hint is extra: never let it spoil the reply
            log.warning("Skipped the store price hint for %r: %s", item.name, error)
            return None

    # All at once, not one after another: 4 items take as long as 1.
    found = await asyncio.gather(*(look_up(item) for item in items[:MAX_HINTS]))
    return [pair for pair in found if pair is not None]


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
    found: Sequence[FindResult] | None = None,
    store_note: str | None = None,
    hints: Sequence[FindResult] = (),
    estimate: Estimate | None = None,
) -> str:
    """Turn a chat result into the bot's reply. `found` is what the group's store has, for questions;
    `hints` are store prices for items that don't have one yet."""
    text = _reply_text(result, me, found, store_note, estimate)
    extra = formatting.price_hints(hints)
    return f"{text}\n{extra}" if extra else text


def _reply_text(
    result: ChatResult,
    me: str,
    found: Sequence[FindResult] | None,
    store_note: str | None,
    estimate: Estimate | None = None,
) -> str:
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
        return formatting.shopping_list(result.shopping, estimate)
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


def _question_reply(
    result: QuestionAnswered, found: Sequence[FindResult] | None = None, store_note: str | None = None
) -> str:
    """Answer a question with what we know: the list, last time's price, and the group's store if connected."""
    if found:
        store_text = formatting.found(found[0]) if len(found) == 1 else formatting.compared(found)
        if store_note:
            store_text += f"\n{store_note}"
    else:
        store_text = store_note or NO_STORE_YET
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
