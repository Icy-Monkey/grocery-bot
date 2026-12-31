"""Rules for the grocery list itself: naming items and finding them."""

import re
from collections.abc import Mapping, Sequence

from core.errors import GroceryError
from core.models import Item

MAX_NAME_LENGTH = 50

_ITEM_NUMBER = re.compile(r"#(\d+)")


# Discord mentions (<@123>, <@&123>, <#123>, @everyone) and code marks don't belong in a name.
_MENTION = re.compile(r"<[@#][!&]?\d+>|@everyone|@here|`")


def _has_a_word(name: str) -> bool:
    """A letter (any language) or an emoji: '7up', 'jalapeño', '🍌'. Not '4.99' or '-1 )'."""
    return bool(re.search(r"[^\W\d_]", name)) or any(ord(char) >= 0x2190 for char in name)


def clean_item_name(raw: str) -> str:
    """Tidy an item name and check it's usable."""
    name = " ".join(_MENTION.sub(" ", raw).split())  # drop mentions, trim, collapse spaces
    if not name:
        raise GroceryError("An item needs a name, like milk.")
    if not _has_a_word(name):
        raise GroceryError(f"'{name}' doesn't look like an item. Give it a name, like milk.")
    if len(name) > MAX_NAME_LENGTH:
        raise GroceryError(f"Item names can be at most {MAX_NAME_LENGTH} characters.")
    if _ITEM_NUMBER.fullmatch(name):
        raise GroceryError(f"'{name}' looks like an item number. Give the item a real name.")
    return name


def priced_total(items: Sequence[Item]) -> int:
    """The sum of all known prices, in cents."""
    return sum(item.price_cents for item in items if item.price_cents is not None)


def unpriced(items: Sequence[Item]) -> list[Item]:
    """Items that still need a price."""
    return [item for item in items if item.price_cents is None]


def same_name(items: Sequence[Item], item: Item) -> list[Item]:
    """Other items on the list with the same name (any capitalization)."""
    return [other for other in items if other.id != item.id and other.name.casefold() == item.name.casefold()]


def _without_amount(name: str) -> str:
    """'spinach (1 bag)' -> 'spinach' (lowercase)."""
    return re.sub(r"\s*\([^)]*\)$", "", name).casefold()


def find_item(
    items: Sequence[Item], query: str, requester_id: int, names: Mapping[int, str]
) -> Item:
    """Find the item someone means by a name or a number like '#7'.

    Duplicate names are allowed (docs/decisions/0005), so:
    1. A number always means exactly that item.
    2. A name matching one item means that item.
    3. If several match but exactly one was added by the requester, use theirs.
    4. Otherwise, don't guess: ask for the number.
    """
    query = query.strip()
    number = _ITEM_NUMBER.fullmatch(query)
    if number:
        for item in items:
            if item.id == int(number.group(1)):
                return item
        raise GroceryError(f"There's no item {query} on the list. Check the numbers with /list.")

    wanted = query.casefold()
    tests = (
        lambda name: name.casefold() == wanted,  # "milk"
        lambda name: _without_amount(name) == wanted,  # "spinach" finds "spinach (1 bag)"
        lambda name: re.search(rf"\b{re.escape(wanted)}\b", _without_amount(name)) is not None,  # "Lactaid 2% milk"
    )
    matches = []
    for test in tests:
        matches = [item for item in items if test(item.name)]
        if matches:
            break
    if not matches:
        raise GroceryError(f"There's no {query} on the list. See what's there with /list.")
    if len(matches) == 1:
        return matches[0]

    mine = [item for item in matches if item.added_by == requester_id]
    if len(mine) == 1:
        return mine[0]

    options = ", ".join(f"#{item.id} (added by {names.get(item.added_by, '?')})" for item in matches)
    raise GroceryError(
        f"There are {len(matches)} items called {query}: {options}. "
        f"Use the number instead, like #{matches[-1].id}."
    )
