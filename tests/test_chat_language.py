"""Tests for core/chat.py: reading everyday messages to the bot.

Each row is something a roommate might really type, and what it should mean.
To teach the bot a new phrase: add a row here first, watch it fail, then
change the patterns in core/chat.py until it passes.
"""

import pytest

from core.chat import (
    PaidBack,
    Rename,
    VagueAdd,
    AddItems,
    ChangeSplit,
    Details,
    Greeting,
    Help,
    Join,
    NotUnderstood,
    RecordPayment,
    RemoveItems,
    SetPrice,
    ShowBalances,
    ShowList,
    Thanks,
    clean_message,
    name_with_kind,
    read_details,
    understand,
    yes_or_no,
)
from core.errors import GroceryError


@pytest.mark.parametrize("text, cleaned", [
    ("hey can u pls add milk thanks!", "add milk"),
    ("Could you please add eggs?", "add eggs"),
    ("yo bot, show the list", "show the list"),
    ("i want you to add bread please", "add bread"),
    ("  add   milk  ", "add milk"),
])
def test_politeness_and_filler_are_ignored(text, cleaned):
    assert clean_message(text) == cleaned


@pytest.mark.parametrize("text, names", [
    ("add milk", ("milk",)),
    ("can u add milk into the cart", ("milk",)),
    ("put eggs on the list", ("eggs",)),
    ("add milk, eggs and bread", ("milk", "eggs", "bread")),
    ("add milk and eggs", ("milk", "eggs")),
    ("add mac and cheese", ("mac and cheese",)),
    ("add milk, half and half and salt and pepper", ("milk", "half and half", "salt and pepper")),
    ("we need milk", ("milk",)),
    ("we're out of paper towels", ("paper towels",)),
    ("we are out of eggs", ("eggs",)),
    ("out of coffee", ("coffee",)),
    ("running low on dish soap", ("dish soap",)),
    ("i need some bananas", ("bananas",)),
    ("grab some more apples too", ("apples",)),
    ("pick up 2 gallons of milk", ("milk (2 gallons)",)),
    ("add Lactaid 2% milk", ("Lactaid 2% milk",)),
    ("buy chips + salsa", ("chips", "salsa")),
])
def test_adding_items(text, names):
    intent = understand(text)
    assert isinstance(intent, AddItems)
    assert intent.names == names


@pytest.mark.parametrize("text, price", [
    ("add milk for $4.99", 499),
    ("add milk for 4.99", 499),
    ("add milk $4.99", 499),
    ("add milk 4.99", 499),
    ("add milk, it's $5", 500),
    ("add milk for 5 dollars", 500),
    ("add milk 5 bucks", 500),
    ("add 2% milk", None),  # a size, not a price
    ("add 12 oz coffee", None),
    ("add milk 1.5 gal", None),
    ("add 2 gallons of milk", None),
])
def test_adding_with_a_price(text, price):
    intent = understand(text)
    assert isinstance(intent, AddItems)
    assert intent.price_cents == price


def test_a_size_stays_in_the_name():
    assert understand("add 2% milk for $3.49").names == ("2% milk",)
    assert understand("add 12 oz coffee").names == ("coffee (12 oz)",)


@pytest.mark.parametrize("text, split", [
    ("add milk", None),
    ("add milk split evenly", "everyone"),
    ("add milk and split it evenly", "everyone"),
    ("add milk for everyone", "everyone"),
    ("add milk for the house", "everyone"),
    ("add milk split between all of us", "everyone"),
    ("add milk just for me", "me"),
    ("add milk, it's just for me", "me"),
    ("can you add milk for me", None),  # just polite
    ("add milk for me only", "me"),
    ("add milk split with Sam", "me, Sam"),
    ("add milk split between me and Sam", "me, Sam"),
    ("add milk split between Sam and Alex", "Sam, Alex"),
    ("add milk split with <@123>", "me, <@123>"),
    ("add milk for me and Sam", "me, Sam"),
])
def test_adding_with_a_split(text, split):
    intent = understand(text)
    assert isinstance(intent, AddItems)
    assert intent.names == ("milk",)
    assert intent.split_text == split


def test_everything_at_once():
    assert understand("hey can you add 2 gallons of milk to the list for $7.50 split with Sam please") == AddItems(
        ("milk (2 gallons)",), 750, "me, Sam"
    )


def test_a_price_of_zero_is_refused_kindly():
    with pytest.raises(GroceryError, match="more than"):
        understand("add milk for $0")


@pytest.mark.parametrize("text, names", [
    ("remove milk", ("milk",)),
    ("take milk off the list", ("milk",)),
    ("delete the eggs from the cart", ("eggs",)),
    ("remove milk and eggs", ("milk", "eggs")),
    ("we don't need bread anymore", ("bread",)),
    ("i dont need the chips", ("chips",)),
    ("nvm the milk", ("milk",)),
    ("cross off apples", ("apples",)),
    ("get rid of the soda", ("soda",)),
])
def test_removing_items(text, names):
    assert understand(text) == RemoveItems(names)


@pytest.mark.parametrize("text, intent", [
    ("milk is $4.99", SetPrice("milk", 499)),
    ("milk was 4.99", SetPrice("milk", 499)),
    ("the eggs cost 3.50", SetPrice("eggs", 350)),
    ("set milk to 4.99", SetPrice("milk", 499)),
    ("set the price of milk to $5", SetPrice("milk", 500)),
    ("milk price is 4", SetPrice("milk", 400)),
    ("milk is the same as last time", SetPrice("milk", None)),
    ("milk for 4.99", SetPrice("milk", 499)),
])
def test_setting_prices(text, intent):
    assert understand(text) == intent


@pytest.mark.parametrize("text, intent", [
    ("split the milk with Sam", ChangeSplit("milk", "me, Sam")),
    ("split milk between Sam and Alex", ChangeSplit("milk", "Sam, Alex")),
    ("split the pizza evenly", ChangeSplit("pizza", "everyone")),
    ("the chips are just for me", ChangeSplit("chips", "me")),
    ("milk is just for me", ChangeSplit("milk", "me")),
    ("the ice cream is mine", ChangeSplit("ice cream", "me")),
])
def test_changing_who_shares(text, intent):
    assert understand(text) == intent


@pytest.mark.parametrize("text, intent_type", [
    ("list", ShowList),
    ("show the list", ShowList),
    ("what's on the list?", ShowList),
    ("whats in the cart", ShowList),
    ("what do we need", ShowList),
    ("show me the shopping list", ShowList),
    ("who owes what", ShowBalances),
    ("how much do I owe", ShowBalances),
    ("balances", ShowBalances),
    ("what's my tab", ShowBalances),
    ("i paid", RecordPayment),
    ("I bought everything", RecordPayment),
    ("i just paid for the groceries", RecordPayment),
    ("i did the shopping", RecordPayment),
    ("join", Join),
    ("add me", Join),
    ("count me in", Join),
    ("help", Help),
    ("what can you do?", Help),
    ("", Greeting),
    ("hi", Greeting),
    ("hey", Greeting),
    ("good morning", Greeting),
    ("thanks!", Thanks),
    ("thank you", Thanks),
    ("perfect", Thanks),
])
def test_other_requests(text, intent_type):
    assert isinstance(understand(text), intent_type)


@pytest.mark.parametrize("text, guess", [
    ("paper towels", AddItems(("paper towels",))),
    ("ad milk", AddItems(("milk",))),
    ("remvoe eggs", RemoveItems(("eggs",))),
    ("shwo", ShowList()),
    ("what is the meaning of life", None),
    ("the weather is nice today and I like turtles", None),
])
def test_unclear_messages_get_a_guess(text, guess):
    assert understand(text) == NotUnderstood(guess)


@pytest.mark.parametrize("text, answer", [
    ("yes", True), ("yep", True), ("sure", True), ("go ahead", True), ("Yes please!", True),
    ("no", False), ("nah", False), ("cancel", False), ("never mind", False),
    ("milk", None), ("maybe", None),
])
def test_yes_or_no(text, answer):
    assert yes_or_no(text) is answer


@pytest.mark.parametrize("text, details", [
    ("Lactaid 2%, 4.99, everyone", Details(kind="Lactaid 2%", price_cents=499, split_text="everyone")),
    ("lactaid 2 percent, $4.99, split evenly", Details(kind="lactaid 2%", price_cents=499, split_text="everyone")),
    ("organic", Details(kind="organic")),
    ("4.99", Details(price_cents=499)),
    ("$5", Details(price_cents=500)),
    ("5", Details(price_cents=500)),
    ("just me", Details(split_text="me")),
    ("everyone", Details(split_text="everyone")),
    ("me and Sam", Details(split_text="me, Sam")),
    ("split with Sam", Details(split_text="me, Sam")),
    ("any brand, 3.50, just me", Details(price_cents=350, split_text="me")),
    ("same as last time, everyone", Details(same_price=True, split_text="everyone")),
    ("Horizon whole milk for $6 split with Sam and Alex", Details(kind="Horizon whole milk", price_cents=600, split_text="me, Sam, Alex")),
    ("any", Details(skip=True)),
    ("just add it", Details(skip=True)),
    ("doesn't matter", Details(skip=True)),
    ("yes", Details(skip=True)),
    ("no", Details(skip=True)),
    ("hmm what", Details(question="what")),  # not a brand
    ("is the organic one better?", Details(question="is the organic one better")),
    ("wait which milk", Details(question="which milk")),
    # From trying it in Discord (2026-12-30):
    ("it will be for me, and do they have one percent?", Details(kind="1%", split_text="me", question="do they have 1%")),
    ("2 percent, just me", Details(kind="2%", split_text="me")),
    ("folgers i guess, around 9 bucks, split it between me and sam", Details(kind="folgers", price_cents=900, split_text="me, sam")),
    ("idk, whatever's cheapest", Details(skip=True)),
    ("greek, and it's for everyone", Details(kind="greek", split_text="everyone")),
    ("4.99 per gallon", Details(price_cents=499)),
    ("$12.99/lb", Details(price_cents=1299)),
    ("five dollars", Details(price_cents=500)),
    ("a dollar fifty", Details(price_cents=150)),
    ("two fifty", Details(price_cents=250)),
    ("ok just 4.99", Details(price_cents=499)),
    ("how much is it usually?", Details(question="how much is it usually")),
    ("split with the guy downstairs", Details()),  # not a person's name
    ("for me and Sam", Details(split_text="me, Sam")),
])
def test_answers_to_the_bots_questions(text, details):
    assert read_details(text) == details


@pytest.mark.parametrize("text, cleaned", [
    ("add soda for five dollars", "add soda for $5.00"),
    ("it was twelve bucks", "it was $12.00"),
    ("3 dollars and 50 cents", "$3.50"),
    ("one percent milk", "1% milk"),
    ("add milk 2 percent", "add milk 2%"),
    ("that one", "that one"),  # not a number here
])
def test_number_words_become_digits(text, cleaned):
    assert clean_message(text) == cleaned


def test_brand_words_join_the_name():
    assert name_with_kind("milk", "Lactaid 2%") == "Lactaid 2% milk"
    assert name_with_kind("milk", "Lactaid whole milk") == "Lactaid whole milk"


@pytest.mark.parametrize("text, intent", [
    ("add a dozen eggs", AddItems(("eggs (dozen)",))),
    ("add bananas x6", AddItems(("bananas (6)",))),
    ("add 6 bananas", AddItems(("bananas (6)",))),
    ("add a bag of chips", AddItems(("chips (1 bag)",))),
    ("grab some oranges and a couple avocados", AddItems(("oranges", "avocados"))),
    ("add eggs for 3.99 and milk for 4.50", AddItems(("eggs", "milk"), None, None, (399, 450))),
    ("put chips on there for sam and alex", AddItems(("chips",), None, "sam, alex")),
    ("add pasta for mac and cheese", AddItems(("pasta for mac and cheese",))),  # a dish, not two people
    ("we need stuff for tacos", VagueAdd("tacos")),
    ("add some groceries", VagueAdd()),
])
def test_adding_with_amounts_prices_and_people(text, intent):
    assert understand(text) == intent


@pytest.mark.parametrize("text, intent", [
    ("rename milk to oat milk", Rename("milk", "oat milk")),
    ("change the milk to almond milk", Rename("milk", "almond milk")),
    ("oops i meant almond milk", Rename(None, "almond milk")),
    ("change the milk to just me", ChangeSplit("milk", "me")),
    ("change milk to 4.99", SetPrice("milk", 499)),
    ("make it 5 dollars", SetPrice("it", 500)),
    ("wait no, milk is 3.99", SetPrice("milk", 399)),
])
def test_corrections(text, intent):
    assert understand(text) == intent


@pytest.mark.parametrize("text, intent", [
    ("I paid Sam back $5", PaidBack("Sam", 500)),
    ("i paid sam back", PaidBack("sam")),
    ("i venmoed alex 12 bucks", PaidBack("alex", 1200)),
    ("sent 10 to sam", None),  # needs "I"
    ("i sent $10 to sam", PaidBack("sam", 1000)),
    ("settled up with <@1002>", PaidBack("<@1002>")),
    ("i paid for everything", RecordPayment()),  # paying for the list, not paying someone back
])
def test_paying_someone_back(text, intent):
    result = understand(text)
    assert result == intent if intent else not isinstance(result, PaidBack)
