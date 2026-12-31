"""Tests for intent_from_ai in core/chat.py: trusting a model's answer only when the message backs it up.

The answers below are real ones from the qwen2.5:3b model (or small edits of them).
"""

import pytest

from core.chat import (
    AddItems,
    ChangeSplit,
    Help,
    RecordPayment,
    RemoveItems,
    SetPrice,
    ShowBalances,
    intent_from_ai,
)


def ai(action, items=(), price=None, split=None):
    return {"action": action, "items": list(items), "price": price, "split": split}


@pytest.mark.parametrize("message, answer, intent", [
    ("we're out of eggs", ai("add", ["eggs"], split="everyone"), AddItems(("eggs",))),  # made-up split dropped
    ("grab some oranges and a couple avocados", ai("add", ["oranges", "avocados"]), AddItems(("oranges", "avocados"))),
    ("can we get toilet paper? sam and i will pay", ai("add", ["toilet paper"], split="me, Sam"),
     AddItems(("toilet paper",), None, "me, Sam")),
    ("throw some cheez-its on there, like 4 bucks", ai("add", ["cheez-its"], 4), AddItems(("cheez-its",), 400)),
    ("nvm we don't need the bread anymore", ai("remove", ["bread"]), RemoveItems(("bread",))),
    ("what do i owe", ai("show_balances"), ShowBalances()),
    ("I just got back from kroger, covered everything", ai("paid"), RecordPayment()),
    ("the pizza was 18.50", ai("set_price", ["pizza"], 18.5), SetPrice("pizza", 1850)),
    ("chips are only mine", ai("change_split", ["chips"], split="I"), ChangeSplit("chips", "me")),
    ("help, what can you do", ai("help"), Help()),
    ("get milk, we'll all split it", ai("add", ["milk"], split="everyone"), AddItems(("milk",), None, "everyone")),
])
def test_trusted_answers(message, answer, intent):
    assert intent_from_ai(answer, message) == intent


@pytest.mark.parametrize("message, answer", [
    ("we're out of eggs", ai("add", ["eggs", "bacon"])),  # bacon was never said
    ("get bread", ai("add", ["bread"], 3.99)),  # no number in the message, so no price...
    ("did anyone pay for last week yet", ai("paid")),  # a question, not "I paid"
    ("what's the weather tomorrow", ai("help")),  # not asking for help
    ("lol", ai("unclear")),
    ("milk is 4.99", ai("set_price", ["milk"], None)),  # no price
    ("chips for Sam", ai("change_split", ["chips"], split="Alex")),  # Alex wasn't mentioned
    ("anything", "not even a dict"),
    ("add milk", ai("add", [3])),
    ("add milk for 0", ai("add", ["milk"], 0)),
])
def test_untrusted_answers_are_thrown_away(message, answer):
    result = intent_from_ai(answer, message)
    assert result is None or (isinstance(result, AddItems) and result.price_cents is None)


def test_a_price_only_goes_with_one_item():
    assert intent_from_ai(ai("add", ["milk", "eggs"], 5), "milk and eggs, 5 bucks") == AddItems(("milk", "eggs"))
