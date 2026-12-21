"""Tests for core/splitting.py: every money rule in spec section 4, plus edge cases."""

import itertools

import pytest

from core.errors import GroceryError
from core.models import Item, SplitType
from core.splitting import calculate_trip, item_shares, split_evenly

JACKSON, SAM, ALEX = 1, 2, 3  # ids are join order


def item(item_id, price, added_by, split_among, name="milk"):
    return Item(item_id, name, price, SplitType.PEOPLE, added_by, tuple(split_among))


def test_worked_example_from_the_spec():
    """Spec section 4: milk at $10.00 added by Jackson, split three ways, Sam pays."""
    milk = item(1, 1000, JACKSON, [JACKSON, SAM, ALEX])

    trip = calculate_trip([milk], payer_id=SAM)

    assert trip.item_shares[milk.id] == {JACKSON: 334, SAM: 333, ALEX: 333}
    assert trip.debts == {JACKSON: 334, ALEX: 333}  # Sam doesn't owe himself
    assert trip.total_cents == 1000


def test_leftover_cents_start_with_the_adder_then_join_order():
    # Alex added it: Alex gets the first extra cent, then Jackson (joined first).
    shares = item_shares(item(1, 1001, ALEX, [JACKSON, SAM, ALEX]))

    assert shares == {ALEX: 334, JACKSON: 334, SAM: 333}


def test_adder_not_in_split_means_plain_join_order():
    shares = item_shares(item(1, 101, JACKSON, [SAM, ALEX]))

    assert shares == {SAM: 51, ALEX: 50}


def test_one_person():
    assert split_evenly(429, [SAM]) == {SAM: 429}


def test_one_cent_among_three():
    assert split_evenly(1, [JACKSON, SAM, ALEX]) == {JACKSON: 1, SAM: 0, ALEX: 0}


def test_price_that_divides_evenly():
    assert split_evenly(900, [JACKSON, SAM, ALEX]) == {JACKSON: 300, SAM: 300, ALEX: 300}


@pytest.mark.parametrize("price", [1, 2, 99, 100, 101, 1000, 1001, 9999, 12345])
@pytest.mark.parametrize("people", [1, 2, 3, 4, 7])
def test_shares_always_add_up_exactly(price, people):
    shares = split_evenly(price, list(range(people)))

    assert sum(shares.values()) == price
    assert max(shares.values()) - min(shares.values()) <= 1  # as even as possible


def test_trip_adds_up_shares_across_items():
    milk = item(1, 1000, JACKSON, [JACKSON, SAM, ALEX])
    chips = item(2, 350, SAM, [SAM], name="chips")
    pizza = item(3, 1500, ALEX, [SAM, ALEX], name="pizza")

    trip = calculate_trip([milk, chips, pizza], payer_id=JACKSON)

    assert trip.shares == {JACKSON: 334, SAM: 333 + 350 + 750, ALEX: 333 + 750}
    assert trip.debts == {SAM: 1433, ALEX: 1083}
    assert trip.total_cents == 2850
    assert sum(trip.shares.values()) == trip.total_cents


def test_payer_who_shares_nothing_is_owed_everything():
    chips = item(1, 350, SAM, [SAM], name="chips")

    trip = calculate_trip([chips], payer_id=JACKSON)

    assert trip.debts == {SAM: 350}


def test_paying_only_for_yourself_creates_no_debts():
    chips = item(1, 350, JACKSON, [JACKSON], name="chips")

    assert calculate_trip([chips], payer_id=JACKSON).debts == {}


def test_items_without_a_price_are_named():
    milk = item(1, None, JACKSON, [JACKSON])

    with pytest.raises(GroceryError, match=r"Milk has no price yet. Use `/price milk 3.99`."):
        calculate_trip([milk], payer_id=JACKSON)

    eggs = item(2, None, JACKSON, [JACKSON], name="eggs")
    with pytest.raises(GroceryError, match="no price yet: milk, eggs"):
        calculate_trip([milk, eggs], payer_id=JACKSON)


def test_empty_list_cannot_be_paid():
    with pytest.raises(GroceryError, match="list is empty"):
        calculate_trip([], payer_id=JACKSON)


def test_every_payer_and_split_combination_balances():
    """Whoever pays, money owed to them plus their own share equals the total."""
    people = [JACKSON, SAM, ALEX]
    for size in (1, 2, 3):
        for group in itertools.combinations(people, size):
            for payer in people:
                milk = item(1, 1001, group[0], group)
                trip = calculate_trip([milk], payer_id=payer)
                assert sum(trip.debts.values()) + trip.shares.get(payer, 0) == 1001
