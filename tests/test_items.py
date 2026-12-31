"""Tests for core/items.py: item names and finding the item someone means."""

import pytest

from core.errors import GroceryError
from core.items import clean_item_name, find_item
from core.models import Item, SplitType

JACKSON, SAM = 1, 2
NAMES = {JACKSON: "Jackson", SAM: "Sam"}


def item(item_id: int, name: str, added_by: int) -> Item:
    return Item(item_id, name, None, SplitType.ME, added_by, (added_by,))


MILK = item(1, "milk", JACKSON)
JACKSONS_CHIPS = item(4, "chips", JACKSON)
SAMS_CHIPS = item(7, "chips", SAM)
LIST = [MILK, JACKSONS_CHIPS, SAMS_CHIPS]


def test_clean_name_trims_and_collapses_spaces():
    assert clean_item_name("  oat   milk ") == "oat milk"


@pytest.mark.parametrize("bad", ["", "   ", "x" * 51, "#7"])
def test_clean_name_rejects_bad_names(bad):
    with pytest.raises(GroceryError):
        clean_item_name(bad)


def test_find_by_unique_name_ignores_case():
    assert find_item(LIST, "MILK", SAM, NAMES) == MILK


def test_find_by_number():
    assert find_item(LIST, "#7", JACKSON, NAMES) == SAMS_CHIPS


def test_duplicate_name_picks_your_own():
    assert find_item(LIST, "chips", SAM, NAMES) == SAMS_CHIPS
    assert find_item(LIST, "chips", JACKSON, NAMES) == JACKSONS_CHIPS


def test_duplicate_name_asks_for_number_when_neither_is_yours():
    alex = 3
    with pytest.raises(GroceryError, match=r"#4 \(added by Jackson\), #7 \(added by Sam\)"):
        find_item(LIST, "chips", alex, NAMES)


def test_missing_item_and_missing_number():
    with pytest.raises(GroceryError, match="no eggs"):
        find_item(LIST, "eggs", JACKSON, NAMES)
    with pytest.raises(GroceryError, match="no item #99"):
        find_item(LIST, "#99", JACKSON, NAMES)


def test_same_name_ignores_capitals_and_the_item_itself():
    from core.items import same_name

    milk1, milk2, eggs = item(1, "milk", 1), item(2, "Milk", 1), item(3, "eggs", 1)
    assert same_name([milk1, milk2, eggs], milk2) == [milk1]
    assert same_name([milk1, milk2, eggs], eggs) == []
