"""Tests for core/stats.py."""

from core.models import Item, SplitType, Trip
from core.stats import spending_stats

JACKSON, SAM, ALEX = 1, 2, 3


def trip(trip_id, payer, items):
    total = sum(item.price_cents for item in items)
    return Trip(trip_id, payer, total, "2026-12-20T10:00:00Z", tuple(items), ())


def item(item_id, name, price, split_among, added_by=JACKSON):
    return Item(item_id, name, price, SplitType.PEOPLE, added_by, tuple(split_among), trip_id=1)


def test_stats_across_trips():
    trips = [
        trip(1, SAM, [item(1, "milk", 900, [JACKSON, SAM, ALEX]), item(2, "chips", 300, [SAM])]),
        trip(2, JACKSON, [item(3, "Milk", 600, [JACKSON, SAM])]),
    ]

    stats = spending_stats(trips)

    assert stats.trip_count == 2
    assert stats.total_cents == 1800
    assert stats.paid_by == {SAM: 1200, JACKSON: 600}
    assert stats.shares == {SAM: 300 + 300 + 300, JACKSON: 300 + 300, ALEX: 300}
    assert sum(stats.shares.values()) == stats.total_cents
    assert stats.top_items == [("milk", 1500), ("chips", 300)]  # "Milk" and "milk" are one item


def test_stats_with_no_trips():
    stats = spending_stats([])

    assert (stats.trip_count, stats.total_cents, stats.paid_by, stats.top_items) == (0, 0, {}, [])
