"""Splitting prices to the cent and working out who owes the payer (spec section 4).

Rules:
- Divide a price evenly; leftover cents go one each, starting with whoever
  added the item, then in the order people joined. Shares always add up
  exactly to the price.
- The payer's own share counts as already paid.
- One debt per person who owes the payer anything for the trip.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from core.errors import GroceryError
from core.items import unpriced
from core.models import Item


@dataclass(frozen=True)
class TripBreakdown:
    """Everything a /paid works out, ready to save and show."""

    total_cents: int
    item_shares: dict[int, dict[int, int]]  # item id -> {person id: cents}
    shares: dict[int, int]  # person id -> their share of the whole trip, payer included
    debts: dict[int, int]  # person id -> cents they owe the payer (payer never included)


def split_evenly(total_cents: int, people_in_order: Sequence[int]) -> dict[int, int]:
    """Split cents as evenly as possible. Earlier people get the leftover cents.

    split_evenly(1000, [a, b, c]) -> {a: 334, b: 333, c: 333}
    """
    if not people_in_order:
        raise ValueError("Can't split among nobody")
    base, leftover = divmod(total_cents, len(people_in_order))
    return {person: base + (1 if position < leftover else 0)
            for position, person in enumerate(people_in_order)}


def leftover_order(item: Item) -> list[int]:
    """Who gets leftover cents first: the adder (if sharing), then join order."""
    others = [person for person in item.split_among if person != item.added_by]
    if item.added_by in item.split_among:
        return [item.added_by, *others]
    return others


def item_shares(item: Item) -> dict[int, int]:
    """Each sharer's part of one priced item, in cents."""
    if item.price_cents is None:
        raise ValueError(f"Item #{item.id} has no price")
    return split_evenly(item.price_cents, leftover_order(item))


def calculate_trip(items: Sequence[Item], payer_id: int) -> TripBreakdown:
    """Work out shares and debts for buying every item on the list."""
    if not items:
        raise GroceryError("The list is empty, so there's nothing to pay for.")
    missing = unpriced(items)
    if missing:
        raise GroceryError(_missing_prices_message(missing))

    per_item = {item.id: item_shares(item) for item in items}
    shares: dict[int, int] = {}
    for split in per_item.values():
        for person, cents in split.items():
            shares[person] = shares.get(person, 0) + cents

    shares = dict(sorted(shares.items()))  # join order, for tidy output
    debts = {person: cents for person, cents in shares.items() if person != payer_id and cents > 0}
    return TripBreakdown(
        total_cents=sum(item.price_cents for item in items),
        item_shares=per_item,
        shares=shares,
        debts=debts,
    )


def _missing_prices_message(missing: Sequence[Item]) -> str:
    first = missing[0].name
    if len(missing) == 1:
        return f"{first[:1].upper()}{first[1:]} has no price yet. Use `/price {first} 3.99`."
    listed = ", ".join(item.name for item in missing)
    return f"These items have no price yet: {listed}. Use `/price {first} 3.99` for each one."
