"""Tests for mealplan/core/quantities.py."""

from fractions import Fraction as F

import pytest

from mealplan.core.errors import MealPlanError
from mealplan.core.quantities import format_amount, parse_amount, parse_leading


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2", F(2)), ("1.5", F(3, 2)), (".5", F(1, 2)), ("1/2", F(1, 2)), ("1 / 2", F(1, 2)),
        ("1 1/2", F(3, 2)), ("1-1/2", F(3, 2)), ("1½", F(3, 2)), ("1 ½", F(3, 2)), ("¾", F(3, 4)),
        ("a", F(1)), ("An", F(1)), ("twelve", F(12)), ("half", F(1, 2)),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text", ["", "x", "1/0", "1 1/0", "1.2.3", "-2"])
def test_parse_amount_rejects_nonsense(text):
    with pytest.raises(MealPlanError):
        parse_amount(text)


@pytest.mark.parametrize(
    "line, amount, text, rest",
    [
        ("2 cups flour", F(2), "2", "cups flour"),
        ("1 1/2 lb chicken", F(3, 2), "1 1/2", "lb chicken"),
        ("200g butter", F(200), "200", "g butter"),
        ("½ cup sugar", F(1, 2), "½", "cup sugar"),
        ("2-3 cloves garlic", F(3), "2-3", "cloves garlic"),  # a range keeps its upper bound
        ("2 – 3 cloves garlic", F(3), "2 – 3", "cloves garlic"),
        ("1 or 2 eggs", F(2), "1 or 2", "eggs"),
        ("10 to 12 cherry tomatoes", F(12), "10 to 12", "cherry tomatoes"),
        ("1/2-1 cup broth", F(1), "1/2-1", "cup broth"),
        ("2 tomatoes", F(2), "2", "tomatoes"),  # 'to' inside a word isn't a range
        ("2 oranges", F(2), "2", "oranges"),  # neither is 'or'
        ("2 (14 oz) cans tomatoes", F(2), "2", "(14 oz) cans tomatoes"),
        ("a pinch of salt", F(1), "a", "pinch of salt"),
        ("Half an onion", F(1, 2), "Half an", "onion"),
        ("one lemon", F(1), "one", "lemon"),
    ],
)
def test_parse_leading(line, amount, text, rest):
    result = parse_leading(line)
    assert (result.amount, result.text, result.rest) == (amount, text, rest)


@pytest.mark.parametrize(
    "line",
    [
        "salt to taste",
        "apple",  # starts with 'a' but isn't 'a ...'
        "a few sprigs thyme",
        "a little olive oil",
        "2-inch piece ginger",  # a size, not how many
        "1/2-inch slices",
        "8-ounce package cream cheese",
    ],
)
def test_lines_without_a_leading_amount(line):
    result = parse_leading(line)
    assert (result.amount, result.text, result.rest) == (None, "", line)


@pytest.mark.parametrize(
    "amount, text",
    [
        (F(2), "2"), (F(3, 2), "1 1/2"), (F(1, 2), "1/2"), (F(7, 3), "2 1/3"), (F(5, 6), "5/6"),
        (F(0), "0"), (F(5, 48), "0.1"), (F(1, 16), "0.06"), (F(201, 100), "2.01"), (F(1, 1000), "0"),
    ],
)
def test_format_amount(amount, text):
    assert format_amount(amount) == text


def test_round_trip_for_friendly_fractions():
    for denominator in (1, 2, 3, 4, 6, 8):
        for numerator in range(1, 30):
            amount = F(numerator, denominator)
            assert parse_amount(format_amount(amount)) == amount
