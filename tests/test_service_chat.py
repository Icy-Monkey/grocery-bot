"""Tests for services/chat.py: conversations with the bot (temporary database, no Discord)."""

from datetime import datetime, timedelta, timezone

import pytest

from bot.parsing import parse_split
from core.chat import AddItems
from core.models import SplitType
from services.chat import (
    AnsweredThen,
    ConfirmPayback,
    NeedPrices,
    NextToPay,
    PaybackRecorded,
    EXPIRES,
    BalancesShown,
    ChatService,
    ConfirmAddWithPrice,
    ConfirmGuess,
    ConfirmPayment,
    Declined,
    ItemsAdded,
    ItemRenamed,
    ItemsRemoved,
    ItemUpdated,
    Joined,
    ListShown,
    NeedAnswer,
    NeedItems,
    PaymentRecorded,
    PriceSet,
    Problem,
    QuestionAnswered,
    SplitChanged,
    Understood,
)

SERVER_ID = 111222333444555666
JACKSON_ACCOUNT = 1001
SAM_ACCOUNT = 1002
ALEX_ACCOUNT = 1003
START = datetime(2026, 12, 30, 18, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def group(service):
    group_id = service.group_for_server(SERVER_ID)
    service.join(group_id, JACKSON_ACCOUNT, "Jackson")
    service.join(group_id, SAM_ACCOUNT, "Sam")
    service.join(group_id, ALEX_ACCOUNT, "Alex")
    return group_id


@pytest.fixture
def chat(service, clock):
    return ChatService(service, parse_split, clock)


def say(chat, group, text, account=JACKSON_ACCOUNT, name="Jackson"):
    return chat.handle(group, account, name, text)


def open_items(service, group):
    return service.shopping_list(group).items


# --- Adding, and the follow-up questions ---


def test_add_milk_adds_it_and_asks_about_the_rest(chat, service, group):
    result = say(chat, group, "@bot can u add milk into the cart")

    assert isinstance(result, ItemsAdded)
    assert (result.ask_kind, result.ask_price, result.ask_split) == (True, True, True)
    [milk] = open_items(service, group)
    assert milk.name == "milk" and milk.price_cents is None and milk.split_type is SplitType.EVERYONE


def test_answering_the_questions_updates_the_item(chat, service, group):
    say(chat, group, "add milk")

    result = say(chat, group, "Lactaid 2%, 4.99, split evenly")

    assert isinstance(result, ItemUpdated) and result.changed
    [milk] = open_items(service, group)
    assert (milk.name, milk.price_cents) == ("Lactaid 2% milk", 499)
    assert sum(result.item.shares.values()) == 499  # $4.99 split three ways, to the cent
    assert sorted(result.item.shares.values()) == [166, 166, 167]


def test_answers_can_come_one_at_a_time_and_in_any_order(chat, service, group):
    say(chat, group, "add bread")
    assert isinstance(say(chat, group, "just me"), ItemUpdated)
    # One answer ends the questions; later prices go through "bread is ..." like normal.
    assert isinstance(say(chat, group, "bread is 3.25"), PriceSet)
    [bread] = open_items(service, group)
    assert (bread.price_cents, bread.split_type) == (325, SplitType.ME)


def test_answer_with_names_splits_with_those_people(chat, service, group):
    say(chat, group, "add pizza")
    result = say(chat, group, "$20, split with Sam")
    [pizza] = open_items(service, group)
    names = sorted(result.item.people[pid].display_name for pid in pizza.split_among)
    assert names == ["Jackson", "Sam"] and result.item.shares == {pizza.split_among[0]: 1000, pizza.split_among[1]: 1000}


def test_skip_keeps_the_item_as_it_is(chat, service, group):
    say(chat, group, "add eggs")
    result = say(chat, group, "any is fine")
    assert isinstance(result, ItemUpdated) and not result.changed
    assert open_items(service, group)[0].name == "eggs"


def test_an_unreadable_answer_asks_again_and_keeps_waiting(chat, service, group):
    say(chat, group, "add milk")
    assert say(chat, group, "hmm what") == NeedAnswer("milk")
    assert isinstance(say(chat, group, "4.99"), ItemUpdated)
    assert open_items(service, group)[0].price_cents == 499


def test_an_unknown_name_in_the_answer_explains_and_keeps_waiting(chat, service, group):
    say(chat, group, "add milk")
    problem = say(chat, group, "split with Zed")
    assert isinstance(problem, Problem) and "Zed" in problem.message
    assert isinstance(say(chat, group, "split with Sam"), ItemUpdated)


def test_a_new_request_instead_of_an_answer_is_just_done(chat, service, group):
    say(chat, group, "add milk")
    result = say(chat, group, "add eggs for 3.50 just for me")
    assert isinstance(result, ItemsAdded) and not result.ask_kind
    assert [item.name for item in open_items(service, group)] == ["milk", "eggs"]


def test_a_price_for_another_item_is_not_taken_as_the_answer(chat, service, group):
    say(chat, group, "add paper towels")
    assert say(chat, group, "bananas are 1.29") == ConfirmAddWithPrice("bananas", 129)
    assert open_items(service, group)[0].price_cents is None  # the paper towels weren't touched


def test_it_means_the_item_being_asked_about(chat, service, group):
    say(chat, group, "add milk")
    assert isinstance(say(chat, group, "it's 4.99"), ItemUpdated)
    say(chat, group, "add chips")
    assert isinstance(say(chat, group, "it is just for me"), ItemUpdated)
    prices = {item.name: (item.price_cents, item.split_type) for item in open_items(service, group)}
    assert prices == {"milk": (499, SplitType.EVERYONE), "chips": (None, SplitType.ME)}


def test_it_with_nothing_asked_asks_which_item(chat, group):
    problem = say(chat, group, "it is 4.99")
    assert isinstance(problem, Problem) and "Which item" in problem.message


def test_a_stray_yes_is_not_something_to_buy(chat, group):
    assert say(chat, group, "yes") == Understood("not understood")


def test_questions_expire(chat, service, group, clock):
    say(chat, group, "add milk")
    clock.now += EXPIRES + timedelta(seconds=1)
    assert isinstance(say(chat, group, "4.99"), (Understood, ConfirmGuess, Problem))
    assert open_items(service, group)[0].price_cents is None


def test_questions_are_per_person(chat, service, group):
    say(chat, group, "add milk")
    say(chat, group, "add chips", account=SAM_ACCOUNT, name="Sam")
    say(chat, group, "4.99")
    say(chat, group, "2.50", account=SAM_ACCOUNT, name="Sam")
    prices = {item.name: item.price_cents for item in open_items(service, group)}
    assert prices == {"milk": 499, "chips": 250}


def test_everything_in_one_message_asks_nothing(chat, service, group):
    result = say(chat, group, "add milk for $4.99 split evenly")
    assert isinstance(result, ItemsAdded) and not (result.ask_kind or result.ask_price or result.ask_split)
    assert result.items[0].shares is not None


def test_several_items_are_added_without_questions(chat, service, group):
    result = say(chat, group, "add milk, eggs and bread")
    assert len(result.items) == 3 and not result.ask_kind


def test_last_price_is_offered_and_can_be_reused(chat, service, group):
    say(chat, group, "add milk for 4.99 split evenly")
    jackson = service.require_member(group, JACKSON_ACCOUNT)
    service.record_payment(group, jackson)

    added = say(chat, group, "add milk")
    assert added.items[0].last_price == 499
    updated = say(chat, group, "same as last time")
    assert updated.item.item.price_cents == 499


# --- Other requests ---


def test_remove_set_price_and_change_split(chat, service, group):
    say(chat, group, "add milk, eggs")
    assert isinstance(say(chat, group, "milk is $4.99"), PriceSet)
    assert isinstance(say(chat, group, "the eggs are just for me"), SplitChanged)
    removed = say(chat, group, "take the milk off the list")
    assert isinstance(removed, ItemsRemoved) and removed.items[0].name == "milk"
    [eggs] = open_items(service, group)
    assert eggs.split_type is SplitType.ME


def test_a_price_for_something_not_on_the_list_offers_to_add_it(chat, service, group):
    assert say(chat, group, "bananas are 1.29") == ConfirmAddWithPrice("bananas", 129)
    added = say(chat, group, "yes")
    assert isinstance(added, ItemsAdded)
    assert (open_items(service, group)[0].name, open_items(service, group)[0].price_cents) == ("bananas", 129)


def test_paying_asks_first_then_records(chat, service, group):
    say(chat, group, "add milk for 4.99 split evenly")
    assert say(chat, group, "I paid") == ConfirmPayment(1, 499)
    assert open_items(service, group)  # nothing recorded yet
    assert isinstance(say(chat, group, "yes"), PaymentRecorded)
    assert open_items(service, group) == ()


def test_saying_no_to_paying_records_nothing(chat, service, group):
    say(chat, group, "add milk for 4.99")
    say(chat, group, "skip")
    say(chat, group, "i bought everything")
    assert say(chat, group, "no") == Declined()
    assert len(open_items(service, group)) == 1


def test_paying_asks_for_missing_prices_one_by_one(chat, service, group):
    say(chat, group, "add milk, eggs")
    assert say(chat, group, "I paid") == NeedPrices(("milk", "eggs"), "milk")
    after_milk = say(chat, group, "4.99")
    assert isinstance(after_milk, AnsweredThen) and after_milk.then == NeedPrices(("eggs",), "eggs")
    after_eggs = say(chat, group, "3")
    assert after_eggs.then == ConfirmPayment(2, 799)
    assert isinstance(say(chat, group, "yes"), PaymentRecorded)
    assert open_items(service, group) == ()


def test_skipping_a_needed_price_stops_the_payment(chat, service, group):
    say(chat, group, "add milk")
    say(chat, group, "skip")
    say(chat, group, "I paid")
    assert say(chat, group, "skip") == Declined()
    assert len(open_items(service, group)) == 1


def test_unclear_messages_ask_and_yes_does_it(chat, service, group):
    assert say(chat, group, "paper towels") == ConfirmGuess(AddItems(("paper towels",)))
    assert isinstance(say(chat, group, "yep"), ItemsAdded)
    assert open_items(service, group)[0].name == "paper towels"


def test_nonsense_is_not_understood(chat, group):
    assert say(chat, group, "what is the meaning of life") == Understood("not understood")


def test_list_balances_greetings_help(chat, group):
    assert isinstance(say(chat, group, "what's on the list"), ListShown)
    assert isinstance(say(chat, group, "who owes what"), BalancesShown)
    assert say(chat, group, "hi") == Understood("greeting", "Jackson")
    assert say(chat, group, "thanks!") == Understood("thanks", "Jackson")
    assert say(chat, group, "help") == Understood("help")


def test_strangers_are_told_to_join_and_can_join_by_chat(chat, service, group):
    problem = say(chat, group, "add milk", account=9999, name="Riley")
    assert isinstance(problem, Problem) and "join" in problem.message.lower()
    assert isinstance(say(chat, group, "count me in", account=9999, name="Riley"), Joined)
    assert isinstance(say(chat, group, "add milk for 2.00", account=9999, name="Riley"), ItemsAdded)


def test_mistakes_get_friendly_messages(chat, group):
    assert isinstance(say(chat, group, "remove unicorns"), Problem)
    assert isinstance(say(chat, group, "add milk for $0"), Problem)


# --- With an AI model's reading ---


def ai(action, items=(), price=None, split=None):
    return {"action": action, "items": list(items), "price": price, "split": split}


def test_a_trusted_ai_reading_beats_the_patterns(chat, service, group):
    text = "grab some oranges and a couple avocados"
    assert chat.needs_reading(group, JACKSON_ACCOUNT, text)
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", text, reading=ai("add", ["oranges", "avocados"]))
    assert [item.name for item in open_items(service, group)] == ["oranges", "avocados"]  # not "couple avocados"


def test_an_untrusted_ai_reading_is_ignored(chat, service, group):
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "add milk", reading=ai("add", ["milk", "bacon"]))
    assert [item.name for item in open_items(service, group)] == ["milk"]


def test_an_unclear_message_the_ai_understands(chat, service, group):
    text = "can we get toilet paper? sam and i will pay"
    result = chat.handle(group, JACKSON_ACCOUNT, "Jackson", text, reading=ai("add", ["toilet paper"], split="me, Sam"))
    assert isinstance(result, ItemsAdded) and result.ask_price and not result.ask_split
    [paper] = open_items(service, group)
    assert len(paper.split_among) == 2


def test_no_reading_needed_for_answers_yes_or_greetings(chat, service, group):
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "hi")
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "what's on the list")
    say(chat, group, "add milk")
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "Lactaid 2%, 4.99, everyone")
    assert chat.needs_reading(group, JACKSON_ACCOUNT, "we also need eggs")  # a new request
    say(chat, group, "skip")
    say(chat, group, "milk is 4.99")
    say(chat, group, "I paid")
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "yes")


def test_answers_to_questions_never_use_the_reading(chat, service, group):
    say(chat, group, "add milk")
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "Lactaid 2%, 4.99", reading=ai("add", ["lactaid"], 4.99))
    [milk] = open_items(service, group)
    assert (milk.name, milk.price_cents) == ("Lactaid 2% milk", 499)


def test_a_request_instead_of_an_answer_is_found_by_the_ai(chat, service, group):
    say(chat, group, "add milk")
    text = "we also need eggs"
    assert chat.needs_reading(group, JACKSON_ACCOUNT, text)
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", text, reading=ai("add", ["eggs"]))
    assert [item.name for item in open_items(service, group)] == ["milk", "eggs"]


def test_without_the_ai_an_unreadable_answer_is_asked_again(chat, group):
    say(chat, group, "add milk")
    assert say(chat, group, "we also need eggs") == NeedAnswer("milk")


def test_the_ai_cannot_change_what_the_patterns_understood(chat, service, group):
    result = chat.handle(group, JACKSON_ACCOUNT, "Jackson", "we're out of eggs", reading=ai("show_list"))
    assert isinstance(result, ItemsAdded) and open_items(service, group)[0].name == "eggs"


def test_like_is_not_a_brand(chat, service, group):
    say(chat, group, "add toilet paper")
    say(chat, group, "it's like 6 bucks")
    [paper] = open_items(service, group)
    assert (paper.name, paper.price_cents) == ("toilet paper", 600)


def test_yes_or_no_never_needs_the_ai(chat, group):
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "no")


# --- Questions ---


def test_the_screenshot_answer_applies_the_split_and_kind_and_keeps_asking(chat, service, group):
    say(chat, group, "can you add milk to the list")
    result = say(chat, group, "it will be for me, and do they have one percent?")
    assert isinstance(result, QuestionAnswered) and result.topic == "store"
    assert result.updated and result.still_asking
    [milk] = open_items(service, group)
    assert (milk.name, milk.split_type) == ("1% milk", SplitType.ME)
    assert isinstance(say(chat, group, "3.49"), ItemUpdated)  # still waiting for the price
    assert open_items(service, group)[0].price_cents == 349


def test_how_much_is_it_usually_gives_last_price(chat, service, group):
    say(chat, group, "add milk for 4.99 split evenly")
    service.record_payment(group, service.require_member(group, JACKSON_ACCOUNT))
    say(chat, group, "add milk")
    result = say(chat, group, "how much is it usually?")
    assert result.topic == "price" and result.last_price == 499 and result.still_asking
    assert say(chat, group, "same").item.item.price_cents == 499


def test_store_questions_while_asking_keep_waiting(chat, service, group):
    say(chat, group, "add coffee")
    for question in ("what brands are there", "is it cheaper at walmart"):
        result = say(chat, group, question)
        assert isinstance(result, QuestionAnswered) and result.topic == "store", question
    assert isinstance(say(chat, group, "ok just 8.99"), ItemUpdated)
    assert open_items(service, group)[0].price_cents == 899


def test_questions_as_new_messages(chat, service, group):
    say(chat, group, "add milk for 4.99")
    say(chat, group, "skip")
    milk = say(chat, group, "how much is milk?")
    assert (milk.topic, milk.item.item.price_cents) == ("price", 499)
    assert say(chat, group, "does kroger have oat milk?") == QuestionAnswered("store", "oat milk")
    assert say(chat, group, "how much is it?") == QuestionAnswered("price")


def test_ai_cannot_turn_a_store_question_into_balances(chat, service, group):
    result = chat.handle(group, JACKSON_ACCOUNT, "Jackson", "is it cheaper at walmart", reading=ai("show_balances"))
    assert isinstance(result, QuestionAnswered)


# --- Adding ---


def test_a_price_for_each_item(chat, service, group):
    result = say(chat, group, "add eggs for 3.99 and milk for 4.50")
    assert isinstance(result, ItemsAdded) and not result.ask_price
    assert {item.name: item.price_cents for item in open_items(service, group)} == {"eggs": 399, "milk": 450}


def test_stuff_for_tacos_asks_which_items(chat, service, group):
    assert say(chat, group, "we need stuff for tacos") == NeedItems("tacos")
    assert open_items(service, group) == ()
    say(chat, group, "tortillas, ground beef and salsa")
    assert [item.name for item in open_items(service, group)] == ["tortillas", "ground beef", "salsa"]


def test_the_ai_keeps_the_amount_and_split_the_patterns_found(chat, service, group):
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "add a dozen eggs", reading=ai("add", ["eggs"]))
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "skip")
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "put chips on there for sam and alex", reading=ai("add", ["chips"]))
    eggs, chips = open_items(service, group)
    assert eggs.name == "eggs (dozen)" and len(chips.split_among) == 2


def test_the_ai_cannot_drop_a_price_the_patterns_found(chat, service, group):
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "add eggs for 3 split evenly", reading=ai("add", ["eggs"]))
    assert open_items(service, group)[0].price_cents == 300


def test_the_ai_writing_dozen_eggs_keeps_eggs_dozen(chat, service, group):
    chat.handle(group, JACKSON_ACCOUNT, "Jackson", "add a dozen eggs", reading=ai("add", ["dozen eggs"]))
    assert open_items(service, group)[0].name == "eggs (dozen)"


def test_what_do_we_have_so_far_shows_the_list(chat, group):
    assert isinstance(say(chat, group, "what do we have so far"), ListShown)


# --- Corrections ---


def test_rename_and_i_meant(chat, service, group):
    say(chat, group, "add milk for 4.99 split evenly")
    renamed = say(chat, group, "rename milk to oat milk")
    assert isinstance(renamed, ItemRenamed) and renamed.old_name == "milk"
    say(chat, group, "oops i meant almond milk")
    [milk] = open_items(service, group)
    assert (milk.name, milk.price_cents) == ("almond milk", 499)


def test_it_means_the_last_item_you_worked_on(chat, service, group):
    say(chat, group, "add bread for 3 split evenly")
    assert isinstance(say(chat, group, "make it 3.50"), PriceSet)
    assert isinstance(say(chat, group, "actually it's just for me"), SplitChanged)
    [bread] = open_items(service, group)
    assert (bread.price_cents, bread.split_type) == (350, SplitType.ME)


def test_it_is_per_person(chat, service, group):
    say(chat, group, "add bread for 3 split evenly")
    problem = say(chat, group, "make it 5", account=SAM_ACCOUNT, name="Sam")
    assert isinstance(problem, Problem) and "Which item" in problem.message



def test_paying_someone_back_asks_then_records(chat, service, group):
    say(chat, group, "add pizza for 30 split evenly")
    say(chat, group, "I paid", account=SAM_ACCOUNT, name="Sam")
    say(chat, group, "yes", account=SAM_ACCOUNT, name="Sam")  # Jackson and Alex each owe Sam $10
    assert say(chat, group, "i venmoed sam 4 bucks") == ConfirmPayback("Sam", 400)
    paid = say(chat, group, "yes")
    assert isinstance(paid, PaybackRecorded) and paid.result.remaining.amount_cents == 600
    say(chat, group, "settled up with sam")
    assert isinstance(say(chat, group, "yes"), PaybackRecorded)
    jackson = service.require_member(group, JACKSON_ACCOUNT)
    balances = service.balances(group).balances
    assert balances, "Alex still owes Sam"
    assert all(jackson.id not in (b.debtor_id, b.creditor_id) for b in balances)  # Jackson is square


def test_paying_back_someone_unknown_explains(chat, group):
    problem = say(chat, group, "i paid zed back")
    assert isinstance(problem, Problem) and "zed" in problem.message.lower()


# --- Small talk and unclear messages ---


def test_lol_is_not_something_to_buy_when_the_ai_agrees(chat, group):
    result = chat.handle(group, JACKSON_ACCOUNT, "Jackson", "asdfgh", reading=ai("unclear"))
    assert result == Understood("not understood")


def test_small_talk_and_whose_turn(chat, group):
    assert say(chat, group, "who are you") == Understood("who", "Jackson")
    assert say(chat, group, "tell me a joke") == Understood("joke", "Jackson")
    assert say(chat, group, "who's paying this time?") == NextToPay(None)


# --- Found in the second round of trying it ---


def test_a_huge_price_is_explained_not_a_crash(chat, group):
    assert not chat.needs_reading(group, JACKSON_ACCOUNT, "add milk for 1000000")
    problem = say(chat, group, "add milk for 1000000")
    assert isinstance(problem, Problem) and "too big" in problem.message


def test_spinach_finds_spinach_one_bag(chat, service, group):
    say(chat, group, "can u add like 3 avocados and a bag of spinach")
    assert isinstance(say(chat, group, "the spinach is 3"), PriceSet)
    assert isinstance(say(chat, group, "actually make the spinach just for me"), SplitChanged)
    names = {item.name: item.price_cents for item in open_items(service, group)}
    assert names == {"avocados (3)": None, "spinach (1 bag)": 300}


def test_milk_finds_lactaid_milk_after_the_brand_is_added(chat, service, group):
    say(chat, group, "add milk")
    say(chat, group, "Lactaid 2%")
    assert isinstance(say(chat, group, "milk is 4.99"), PriceSet)


def test_heading_to_the_store_is_not_an_item(chat, service, group):
    assert say(chat, group, "ok i'm heading to the store, i'll get everything") == Understood("shopping", "Jackson")
    assert open_items(service, group) == ()


def test_brands_with_and(chat, service, group):
    say(chat, group, "add ice cream")
    say(chat, group, "ben and jerry's, 5.49")
    assert open_items(service, group)[0].name == "ben and jerry's ice cream"


def test_how_much_is_everything_shows_the_list(chat, group):
    assert isinstance(say(chat, group, "how much is everything so far?"), ListShown)


def test_bare_add_asks_what(chat, group):
    assert say(chat, group, "add") == NeedItems()
    assert say(chat, group, "remove") == Understood("not understood")


def test_a_choice_is_not_a_brand(chat, service, group):
    say(chat, group, "add butter")
    say(chat, group, "what's usually cheaper, salted or unsalted")
    say(chat, group, "salted, 4.79, everyone")
    assert open_items(service, group)[0].name == "salted butter"


def test_shouting_is_lowercased(chat, service, group):
    say(chat, group, "ADD MILK")
    assert open_items(service, group)[0].name == "milk"


def test_split_three_ways_while_asked_about_another_item(chat, service, group):
    say(chat, group, "add wine for 15 split with sam")
    say(chat, group, "add chips")
    assert isinstance(say(chat, group, "split the wine three ways"), SplitChanged)
    wine, chips = open_items(service, group)
    assert (wine.split_type, chips.name) == (SplitType.EVERYONE, "chips")


def test_anything_else_we_need_shows_the_list(chat, group):
    for text in ("anything else we need?", "do we need anything"):
        assert isinstance(say(chat, group, text), ListShown), text
