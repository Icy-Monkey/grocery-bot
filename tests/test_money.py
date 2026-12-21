"""Tests for core/money.py: parsing typed prices into cents and formatting cents."""

import pytest

from core.errors import GroceryError
from core.money import format_cents, parse_cents


@pytest.mark.parametrize(
    "typed, cents",
    [
        ("4.29", 429),
        ("$4.29", 429),
        ("4.5", 450),
        ("4", 400),
        (".99", 99),
        ("0.01", 1),
        (" 12.00 ", 1200),
        ("1,234.56", 123456),
        ("4.", 400),
        ("$ 4.29", 429),
    ],
)
def test_parse_valid_amounts(typed, cents):
    assert parse_cents(typed) == cents


@pytest.mark.parametrize("typed", ["", "abc", "4.299", "-3", "4.2.9", "$", ".", "4 dollars", "1e3", "4 29", "4. 29"])
def test_parse_rejects_invalid_amounts(typed):
    with pytest.raises(GroceryError, match="isn't a price"):
        parse_cents(typed)


def test_parse_rejects_zero():
    with pytest.raises(GroceryError, match="more than"):
        parse_cents("0.00")


def test_parse_rejects_huge_amounts():
    with pytest.raises(GroceryError, match="too big"):
        parse_cents("1000000")


@pytest.mark.parametrize(
    "cents, text",
    [(429, "$4.29"), (5, "$0.05"), (100, "$1.00"), (123456, "$1,234.56"), (-334, "-$3.34")],
)
def test_format_cents(cents, text):
    assert format_cents(cents) == text


@pytest.mark.parametrize("typed", ["1,23", "4,29", "1,2345", ",99"])
def test_commas_only_work_as_thousands_separators(typed):
    with pytest.raises(GroceryError, match="Use a dot for cents"):
        parse_cents(typed)
