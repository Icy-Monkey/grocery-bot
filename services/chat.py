"""Chatting with the bot: one message in, one result out.

The bot remembers what it just asked each person (for EXPIRES), so a reply
like "Lactaid 2%, 4.99, everyone" or "yes" is read as an answer. Everything
it does goes through GroceryService, the same code the slash commands use,
so the rules and the money math are the same either way.

Results are plain data; the bot layer turns them into messages.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from core.chat import (
    AddItems,
    AskedQuestion,
    ChangeSplit,
    Details,
    Greeting,
    Help,
    Intent,
    Join,
    NotUnderstood,
    PaidBack,
    RecordPayment,
    RemoveItems,
    wants_store_price,
    Rename,
    SetPrice,
    ShowBalances,
    SmallTalk,
    ShowList,
    Thanks,
    VagueAdd,
    WhoseTurn,
    intent_from_ai,
    clean_message,
    item_name_with_amount,
    name_with_kind,
    question_topic,
    read_add,
    read_details,
    refers_back,
    understand,
    yes_or_no,
)
from core.errors import GroceryError
from core.balances import next_to_pay
from core.models import Item, Person
from core.splitting import item_shares
from services.grocery import (
    BalanceReport,
    GroceryService,
    JoinResult,
    PaybackResult,
    PersonRef,
    SettleResult,
    ShoppingList,
    SplitRequest,
    TripReport,
)

EXPIRES = timedelta(minutes=15)  # how long the bot waits for an answer to its question


# --- Results ---


@dataclass(frozen=True)
class ItemSummary:
    """Everything worth repeating back about an item: name, price, who shares it, each share."""

    item: Item
    people: dict[int, Person]
    shares: dict[int, int] | None  # person id -> cents; None until it has a price
    last_price: int | None  # what it cost last time, if it was bought before


@dataclass(frozen=True)
class ItemsAdded:
    items: tuple[ItemSummary, ...]
    ask_kind: bool = False  # the bot asks follow-up questions about the one item it added
    ask_price: bool = False
    ask_split: bool = False


@dataclass(frozen=True)
class ItemUpdated:
    item: ItemSummary
    changed: bool = True  # False: they said "any"/"skip", so it stays as it was


@dataclass(frozen=True)
class ItemRenamed:
    old_name: str
    item: ItemSummary


@dataclass(frozen=True)
class ItemsRemoved:
    items: tuple[Item, ...]


@dataclass(frozen=True)
class PriceSet:
    item: ItemSummary


@dataclass(frozen=True)
class SplitChanged:
    item: ItemSummary


@dataclass(frozen=True)
class ListShown:
    shopping: ShoppingList


@dataclass(frozen=True)
class BalancesShown:
    report: BalanceReport
    viewer: Person


@dataclass(frozen=True)
class ConfirmPayment:
    """Recording a payment creates debts, so the bot asks first."""

    item_count: int
    total_cents: int


@dataclass(frozen=True)
class PaymentRecorded:
    report: TripReport


@dataclass(frozen=True)
class ConfirmGuess:
    """'I don't understand. Are you asking me to ...?'"""

    guess: Intent


@dataclass(frozen=True)
class ConfirmAddWithPrice:
    """They set a price for something that isn't on the list: offer to add it."""

    name: str
    price_cents: int


@dataclass(frozen=True)
class Joined:
    result: JoinResult


@dataclass(frozen=True)
class Declined:
    pass


@dataclass(frozen=True)
class NeedAnswer:
    """They were asked about an item but the reply wasn't readable as an answer."""

    item_name: str


@dataclass(frozen=True)
class Understood:
    """Replies that need no data: greetings, thanks, help, and 'I don't understand'."""

    kind: str  # "greeting", "thanks", "help", "not understood"
    name: str = ""


@dataclass(frozen=True)
class QuestionAnswered:
    """A question the bot can only partly answer: last time's price yes, store stock no (not yet)."""

    topic: str  # "price", "store" or "other"
    item_name: str | None = None
    item: ItemSummary | None = None  # the item on the list it's about, if any
    last_price: int | None = None
    updated: bool = False  # the same message also gave a brand, price or split, and it was applied
    still_asking: bool = False  # the bot is still waiting for details about the item


@dataclass(frozen=True)
class NeedItems:
    """'we need stuff for tacos': which items?"""

    topic: str | None = None


@dataclass(frozen=True)
class NeedPrices:
    """'I paid', but some items have no price: ask for them one by one, then confirm."""

    names: tuple[str, ...]
    asking: str


@dataclass(frozen=True)
class AnsweredThen:
    """An answer was used, and here's the next step (the next missing price, or 'shall I record it?')."""

    item: ItemSummary
    then: "ChatResult"


@dataclass(frozen=True)
class ConfirmPayback:
    person: str
    amount_cents: int | None  # None: everything they owe


@dataclass(frozen=True)
class PaybackRecorded:
    result: SettleResult | PaybackResult
    actor: Person


@dataclass(frozen=True)
class NextToPay:
    person: Person | None  # None: everyone's square
    owes_cents: int = 0


@dataclass(frozen=True)
class Problem:
    message: str


ChatResult = (
    ItemsAdded | ItemUpdated | ItemsRemoved | PriceSet | SplitChanged | ListShown | BalancesShown | ConfirmPayment
    | PaymentRecorded | ConfirmGuess | ConfirmAddWithPrice | Joined | Declined | NeedAnswer | Understood | Problem
    | QuestionAnswered | NeedItems | ItemRenamed | NeedPrices | AnsweredThen | ConfirmPayback | PaybackRecorded
    | NextToPay
)


# --- What the bot is waiting for ---


# Readings where the word patterns are most often wrong, so an AI model's reading may do better.
# (Greetings, thanks, help, the list and balances are simple enough for the patterns.)
_AI_MAY_IMPROVE = (AddItems, RemoveItems, SetPrice, ChangeSplit, RecordPayment, NotUnderstood)


def _better_of(patterns: Intent | NotUnderstood, ai: Intent | None) -> Intent | NotUnderstood:
    """The AI's reading, if it can be trusted. If the patterns understood the message, the AI may
    fix the details ('couple avocados' -> 'avocados') but not change what's being asked for."""
    if ai is None:
        return patterns
    if isinstance(patterns, AddItems) and isinstance(ai, AddItems):
        return _merge_adds(patterns, ai)
    if isinstance(patterns, NotUnderstood) or type(ai) is type(patterns):
        return ai
    return patterns


def _ai_says_unclear(reading: object) -> bool:
    return isinstance(reading, dict) and reading.get("action") in ("unclear", "help")


def _merge_adds(patterns: AddItems, ai: AddItems) -> AddItems:
    """The AI's item names ('avocados', not 'couple avocados'), but keep what the patterns found that the
    AI left out: amounts ('eggs (dozen)'), a price or a split ('for sam and alex'), or a price per item."""
    if patterns.prices:
        return patterns
    names = tuple(
        next((p for p in patterns.names if _same_item(p, name)), name) for name in ai.names
    )
    price = ai.price_cents if ai.price_cents is not None else patterns.price_cents
    return AddItems(names, price if len(names) == 1 else None, ai.split_text or patterns.split_text)


def _same_item(pattern_name: str, ai_name: str) -> bool:
    """'eggs (dozen)' and 'eggs' or 'dozen eggs' are the same item."""
    ai = item_name_with_amount(ai_name) or ai_name
    return _without_amount(pattern_name) in (_without_amount(ai), ai_name.casefold())


def _without_amount(name: str) -> str:
    return re.sub(r"\s*\([^)]*\)$", "", name).casefold()


def _readable_answer(text: str) -> bool:
    """True if the text reads as brand / price / split (or 'skip')."""
    try:
        details = read_details(text)
    except GroceryError:
        return True  # e.g. "$0": an answer, just a wrong one; the answer path explains
    return details.skip or not details.empty or bool(details.question and question_topic(details.question))


def _is_answer(intent: Intent | NotUnderstood, waiting: "_AskedAboutItem") -> bool:
    """While waiting for brand/price/split: 'Lactaid 2%, 4.99', 'it's 4.99' or 'how much is it usually?'
    is about that item; 'bananas are 1.29', 'add eggs' or 'how much is milk?' (asked about coffee) is new."""
    if isinstance(intent, NotUnderstood):
        return True
    if isinstance(intent, AskedQuestion):
        return intent.item is None or intent.item.casefold() in waiting.item_name.casefold()
    return isinstance(intent, (SetPrice, ChangeSplit)) and refers_back(intent.name)


@dataclass(frozen=True)
class _AskedAboutItem:
    item_id: int
    item_name: str
    asked_at: datetime
    then_pay: bool = False  # asked for a price because they said "I paid": record it after


@dataclass(frozen=True)
class _AskedForItems:
    asked_at: datetime


@dataclass(frozen=True)
class _AskedYesNo:
    action: Intent  # what to do if they say yes
    asked_at: datetime


class ChatService:
    def __init__(
        self,
        grocery: GroceryService,
        parse_split: Callable[[str], SplitRequest],
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        parse_person: Callable[[str, int], PersonRef] = lambda text, _me: PersonRef(discord_user_id=None, name=text),
    ) -> None:
        self._grocery = grocery
        self._parse_split = parse_split  # the bot's parsers: they know Discord's <@123> mentions
        self._parse_person = parse_person
        self._clock = clock
        self._waiting: dict[tuple[int, int], _AskedAboutItem | _AskedYesNo | _AskedForItems] = {}
        # The item each person last added or changed, for "it's 4.99" or "I meant almond milk".
        self._last_item: dict[tuple[int, int], tuple[int, datetime]] = {}
        # Store prices the bot just showed each person (item id -> cents), for "use the store price".
        self._store_prices: dict[tuple[int, int], tuple[dict[int, int], datetime]] = {}

    def remember_store_prices(
        self, group_id: int, discord_user_id: int, prices: dict[int, int], ask_about: int | None = None
    ) -> None:
        """The bot showed these store prices (item id -> cents); "store price" can use them for a while.
        ask_about: the bot also asked for that item's price, so wait for an answer about it
        (after "the cheapest ones" the bot had stopped waiting, then offered a price)."""
        if not prices:
            return
        key = (group_id, discord_user_id)
        self._store_prices[key] = (dict(prices), self._clock())
        if ask_about is not None and ask_about in prices and not isinstance(self._waiting.get(key), _AskedAboutItem):
            item = self._grocery.open_item(group_id, ask_about)
            self._waiting[key] = _AskedAboutItem(item.id, item.name, self._clock())

    def _store_price(self, group_id: int, discord_user_id: int | None, item_id: int) -> int | None:
        remembered = self._store_prices.get((group_id, discord_user_id)) if discord_user_id is not None else None
        if remembered is None or self._clock() - remembered[1] > EXPIRES:
            return None
        return remembered[0].get(item_id)

    def needs_reading(self, group_id: int, discord_user_id: int, text: str) -> bool:
        """True if an AI model's reading of this message could help, so it's worth asking one.
        Not for 'yes', answers to the bot's questions, greetings or thanks."""
        waiting = self._still_waiting((group_id, discord_user_id))
        if yes_or_no(text) is not None:
            return False
        try:
            intent = understand(text)
        except GroceryError:
            return False  # e.g. "$1,000,000 looks too big": handle() explains it, no AI needed
        if isinstance(waiting, _AskedAboutItem) and _is_answer(intent, waiting):
            return not _readable_answer(text)  # "we also need eggs" isn't an answer; maybe a request
        return isinstance(intent, _AI_MAY_IMPROVE)

    def handle(
        self, group_id: int, discord_user_id: int, display_name: str, text: str, reading: object = None
    ) -> ChatResult:
        """Answer one message from one person. `reading` is an AI model's answer (core.chat.AI_SHAPE),
        if one was asked; it's only used when core.chat.intent_from_ai trusts it."""
        key = (group_id, discord_user_id)
        waiting = self._still_waiting(key)
        self._waiting.pop(key, None)
        try:
            if isinstance(waiting, _AskedYesNo):
                answer = yes_or_no(text)
                if answer is True:
                    return self._do(key, display_name, waiting.action, confirmed=True)
                if answer is False:
                    return Declined()
                # Anything else is a new message: the question is dropped.
            intent = understand(text)
            if waiting is None and isinstance(intent, NotUnderstood) and wants_store_price(text):
                return self._use_store_price(key, display_name)  # "store price" after "skip"
            if isinstance(waiting, _AskedAboutItem) and _is_answer(intent, waiting):
                if reading is not None and not _readable_answer(text):
                    request = intent_from_ai(reading, text)
                    if request is not None:
                        return self._do(key, display_name, request)
                return self._answer_about_item(key, display_name, waiting, text)
            if isinstance(waiting, _AskedForItems) and isinstance(intent, NotUnderstood):
                intent = read_add(clean_message(text)) or intent  # "tortillas, beef and salsa"
            if reading is not None and isinstance(intent, _AI_MAY_IMPROVE):
                intent = _better_of(intent, intent_from_ai(reading, text))
                if isinstance(intent, NotUnderstood) and _ai_says_unclear(reading):
                    intent = NotUnderstood()  # "lol" isn't something to buy, and the AI agrees
            return self._do(key, display_name, intent)
        except GroceryError as error:
            return Problem(str(error))

    def _still_waiting(self, key: tuple[int, int]) -> _AskedAboutItem | _AskedYesNo | _AskedForItems | None:
        waiting = self._waiting.get(key)
        if waiting is not None and self._clock() - waiting.asked_at > EXPIRES:
            return None
        return waiting

    # --- Doing what was asked ---

    def _do(self, key: tuple[int, int], display_name: str, intent: Intent | NotUnderstood, confirmed: bool = False) -> ChatResult:
        group_id, user_id = key
        if isinstance(intent, Greeting):
            return Understood("greeting", display_name)
        if isinstance(intent, Thanks):
            return Understood("thanks", display_name)
        if isinstance(intent, SmallTalk):
            return Understood(intent.kind, display_name)
        if isinstance(intent, Help):
            return Understood("help")
        if isinstance(intent, Join):
            return Joined(self._grocery.join(group_id, user_id, display_name))
        if isinstance(intent, NotUnderstood):
            if intent.guess is None:
                return Understood("not understood")
            self._waiting[key] = _AskedYesNo(intent.guess, self._clock())
            return ConfirmGuess(intent.guess)

        actor = self._grocery.require_member(group_id, user_id, display_name)
        if isinstance(intent, (SetPrice, ChangeSplit)) and refers_back(intent.name):
            return self._change(key, actor, self._last_item_of(key), intent)
        if isinstance(intent, Rename):
            item = self._last_item_of(key) if intent.old is None else self._grocery.find_open_item(group_id, actor, intent.old)
            return self._change(key, actor, item, intent)
        if isinstance(intent, ShowList):
            return ListShown(self._grocery.shopping_list(group_id))
        if isinstance(intent, ShowBalances):
            return BalancesShown(self._grocery.balances(group_id), actor)
        if isinstance(intent, WhoseTurn):
            report = self._grocery.balances(group_id)
            turn = next_to_pay(report.balances)
            return NextToPay(report.people[turn[0]], turn[1]) if turn else NextToPay(None)
        if isinstance(intent, RecordPayment):
            return self._payment(key, actor, confirmed)
        if isinstance(intent, PaidBack):
            return self._payback(key, actor, intent, confirmed)
        if isinstance(intent, AddItems):
            return self._add(key, actor, intent)
        if isinstance(intent, VagueAdd):
            self._waiting[key] = _AskedForItems(self._clock())
            return NeedItems(intent.topic)
        if isinstance(intent, RemoveItems):
            return ItemsRemoved(tuple(self._grocery.remove_item(group_id, actor, name) for name in intent.names))
        if isinstance(intent, SetPrice):
            return self._set_price(key, actor, intent)
        if isinstance(intent, AskedQuestion):
            return self._question(group_id, intent)
        if isinstance(intent, ChangeSplit):
            item = self._grocery.change_split(group_id, actor, intent.name, self._parse_split(intent.split_text))
            return SplitChanged(self._summary(group_id, item, key))
        raise AssertionError(f"Unhandled intent: {intent}")

    def _use_store_price(self, key: tuple[int, int], display_name: str) -> ChatResult:
        """'store price' when the bot isn't waiting for an answer: the item whose store price was just shown,
        if that's clear (their last item, or the only one shown)."""
        group_id, user_id = key
        remembered = self._store_prices.get(key)
        prices = remembered[0] if remembered and self._clock() - remembered[1] <= EXPIRES else {}
        last = self._last_item.get(key)
        item_id = last[0] if last and last[0] in prices else (next(iter(prices)) if len(prices) == 1 else None)
        if item_id is None:
            raise GroceryError("Which item? Say it like `milk is 2.89`, or ask me `how much is milk?` first.")
        self._grocery.require_member(group_id, user_id, display_name)
        item = self._grocery.open_item(group_id, item_id)
        return PriceSet(self._summary(group_id, self._grocery.set_price_by_id(group_id, item.id, prices[item_id]), key))

    def _last_item_of(self, key: tuple[int, int]) -> Item:
        """The item this person just worked on (in the last 15 minutes)."""
        last = self._last_item.get(key)
        if last is None or self._clock() - last[1] > EXPIRES:
            raise GroceryError('Which item do you mean? Say it like "milk is 4.99" or "rename milk to oat milk".')
        return self._grocery.open_item(key[0], last[0])

    def _change(self, key: tuple[int, int], actor: Person, item: Item, intent: SetPrice | ChangeSplit | Rename) -> ChatResult:
        """Change one known item: its price, split or name."""
        group_id = key[0]
        if isinstance(intent, Rename):
            renamed = self._grocery.rename_item(group_id, item.id, intent.new)
            return ItemRenamed(item.name, self._summary(group_id, renamed, key))
        if isinstance(intent, ChangeSplit):
            changed = self._grocery.change_split_by_id(group_id, actor, item.id, self._parse_split(intent.split_text))
            return SplitChanged(self._summary(group_id, changed, key))
        price = intent.price_cents
        if price is None:
            price = self._grocery.shopping_list(group_id).last_price(item)
            if price is None:
                raise GroceryError(f"I don't know what {item.name} cost before. Tell me a price, like 4.99.")
        return PriceSet(self._summary(group_id, self._grocery.set_price_by_id(group_id, item.id, price), key))

    def _add(self, key: tuple[int, int], actor: Person, intent: AddItems) -> ItemsAdded:
        group_id = key[0]
        split = self._parse_split(intent.split_text) if intent.split_text else SplitRequest()
        if intent.prices:  # "eggs for 3.99 and milk for 4.50": each with its own price
            items = [
                item
                for name, price in zip(intent.names, intent.prices)
                for item in self._grocery.add_items(group_id, actor, (name,), price, split)
            ]
            return ItemsAdded(tuple(self._summary(group_id, item) for item in items))
        items = self._grocery.add_items(group_id, actor, intent.names, intent.price_cents, split)
        summaries = tuple(self._summary(group_id, item) for item in items)
        missing_price = intent.price_cents is None
        missing_split = intent.split_text is None
        if len(items) == 1:
            self._last_item[key] = (items[0].id, self._clock())
        if len(items) == 1 and (missing_price or missing_split):
            # Added already (so nothing is lost if nobody answers); ask to fill in the rest.
            self._waiting[key] = _AskedAboutItem(items[0].id, items[0].name, self._clock())
            return ItemsAdded(summaries, ask_kind=True, ask_price=missing_price, ask_split=missing_split)
        return ItemsAdded(summaries)

    def _payment(self, key: tuple[int, int], actor: Person, confirmed: bool) -> ChatResult:
        group_id = key[0]
        shopping = self._grocery.shopping_list(group_id)
        if not shopping.items:
            return Problem("The list is empty, so there's nothing to pay for.")
        if shopping.unpriced:  # ask for the missing prices one at a time, then confirm
            first = shopping.unpriced[0]
            self._waiting[key] = _AskedAboutItem(first.id, first.name, self._clock(), then_pay=True)
            return NeedPrices(tuple(item.name for item in shopping.unpriced), first.name)
        if not confirmed:
            self._waiting[key] = _AskedYesNo(RecordPayment(), self._clock())
            return ConfirmPayment(len(shopping.items), shopping.total_cents)
        return PaymentRecorded(self._grocery.record_payment(group_id, actor))

    def _payback(self, key: tuple[int, int], actor: Person, intent: PaidBack, confirmed: bool) -> ChatResult:
        group_id, user_id = key
        ref = self._parse_person(intent.person, user_id)
        other = self._grocery.resolve_person(group_id, ref)  # check the name before asking
        if not confirmed:
            self._waiting[key] = _AskedYesNo(intent, self._clock())
            return ConfirmPayback(other.display_name, intent.amount_cents)
        if intent.amount_cents is None:
            return PaybackRecorded(self._grocery.settle(group_id, actor, ref), actor)
        return PaybackRecorded(self._grocery.payback(group_id, actor, ref, intent.amount_cents), actor)

    def _set_price(self, key: tuple[int, int], actor: Person, intent: SetPrice) -> ChatResult:
        group_id = key[0]
        open_items = self._grocery.shopping_list(group_id).items
        on_list = any(intent.name.casefold() in item.name.casefold() for item in open_items)
        if not on_list and intent.price_cents is not None:
            action = AddItems((intent.name,), intent.price_cents)
            self._waiting[key] = _AskedYesNo(action, self._clock())
            return ConfirmAddWithPrice(intent.name, intent.price_cents)
        if intent.price_cents is None:
            item = self._grocery.set_price_to_last(group_id, actor, intent.name)
        else:
            item = self._grocery.set_price(group_id, actor, intent.name, intent.price_cents)
        return PriceSet(self._summary(group_id, item, key))

    def _question(self, group_id: int, question: AskedQuestion) -> QuestionAnswered:
        shopping = self._grocery.shopping_list(group_id)
        if question.item is None:
            return QuestionAnswered(question.topic)
        query = question.item.casefold()
        on_list = next((item for item in shopping.items if query in item.name.casefold()), None)
        summary = self._summary(group_id, on_list) if on_list else None
        last = summary.last_price if summary else None
        if last is None:
            last = next((cents for name, cents in shopping.last_prices.items() if query in name), None)
        return QuestionAnswered(question.topic, question.item, summary, last)

    # --- Answers to "which brand? what price? who shares it?" ---

    def _answer_about_item(self, key: tuple[int, int], display_name: str, waiting: _AskedAboutItem, text: str) -> ChatResult:
        group_id, user_id = key
        try:
            details = read_details(text)
        except GroceryError as error:  # e.g. "$0": keep waiting for a proper answer
            self._waiting[key] = waiting
            return Problem(str(error))
        if details.question and (question_topic(details.question) or not details.empty):
            return self._question_while_asking(key, display_name, waiting, details)
        if details.empty and not details.skip:
            self._waiting[key] = waiting
            return NeedAnswer(waiting.item_name)
        item = self._grocery.open_item(group_id, waiting.item_id)
        if details.skip and waiting.then_pay:
            return Declined()  # "skip" a price they need for paying: don't record the payment yet
        if details.skip:
            return ItemUpdated(self._summary(group_id, item), changed=False)
        actor = self._grocery.require_member(group_id, user_id, display_name)
        try:
            summary = self._apply(group_id, actor, item, details)
        except GroceryError:
            self._waiting[key] = waiting  # e.g. an unknown name in the split: let them try again
            raise
        if waiting.then_pay:  # next missing price, or "shall I record it?"
            return AnsweredThen(summary, self._payment(key, actor, confirmed=False))
        return ItemUpdated(summary)

    def _question_while_asking(
        self, key: tuple[int, int], display_name: str, waiting: _AskedAboutItem, details: Details
    ) -> QuestionAnswered:
        """'for me, and do they have 1%?': use what was answered, respond to the question, keep asking."""
        group_id, user_id = key
        item = self._grocery.open_item(group_id, waiting.item_id)
        updated = not details.empty
        if updated:
            actor = self._grocery.require_member(group_id, user_id, display_name)
            summary = self._apply(group_id, actor, item, replace(details, question=None))
        else:
            summary = self._summary(group_id, item)
        self._waiting[key] = replace(waiting, item_name=summary.item.name, asked_at=self._clock())
        topic = question_topic(details.question) or "other"
        return QuestionAnswered(topic, summary.item.name, summary, summary.last_price, updated, still_asking=True)

    def _apply(self, group_id: int, actor: Person, item: Item, details: Details) -> ItemSummary:
        price = details.price_cents
        if details.same_price and price is None:
            price = self._grocery.shopping_list(group_id).last_price(item)
            if price is None:
                raise GroceryError(f"I don't know what {item.name} cost before. Tell me a price, like 4.99.")
        if details.store_price and price is None and details.kind:
            pass  # the price shown was for the old kind: rename, then the bot shows the new kind's price
        elif details.store_price and price is None:
            price = self._store_price(group_id, actor.discord_user_id, item.id)
            if price is None:
                raise GroceryError(
                    f"I haven't looked up {item.name} at your store just now. Ask me `how much is {item.name}?`, "
                    "or tell me a price, like 4.99."
                )
        split = self._parse_split(details.split_text) if details.split_text else None  # check names before changing anything
        if details.kind:
            item = self._grocery.rename_item(group_id, item.id, name_with_kind(item.name, details.kind))
        if price is not None:
            item = self._grocery.set_price_by_id(group_id, item.id, price)
        if split is not None:
            item = self._grocery.change_split_by_id(group_id, actor, item.id, split)
        return self._summary(group_id, item)

    def _summary(self, group_id: int, item: Item, key: tuple[int, int] | None = None) -> ItemSummary:
        """Facts to repeat back about an item. With key: also remember it as this person's last item."""
        if key is not None:
            self._last_item[key] = (item.id, self._clock())
        shopping = self._grocery.shopping_list(group_id)
        shares = item_shares(item) if item.price_cents is not None else None
        return ItemSummary(item, shopping.people, shares, shopping.last_price(item))
