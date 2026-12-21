"""Spending statistics across trips. Plain math on saved trips, no storage."""

from collections.abc import Sequence
from dataclasses import dataclass

from core.models import Trip
from core.splitting import calculate_trip

TOP_ITEMS = 5


@dataclass(frozen=True)
class SpendingStats:
    trip_count: int
    total_cents: int
    paid_by: dict[int, int]  # person id -> what they paid at the store, biggest first
    shares: dict[int, int]  # person id -> their share of what was bought, biggest first
    top_items: list[tuple[str, int]]  # (item name, total cents), most spent first


def spending_stats(trips: Sequence[Trip]) -> SpendingStats:
    """Add up who paid, who it was for, and what it was spent on."""
    paid_by: dict[int, int] = {}
    shares: dict[int, int] = {}
    item_totals: dict[str, int] = {}
    display_names: dict[str, str] = {}
    for trip in trips:
        paid_by[trip.paid_by] = paid_by.get(trip.paid_by, 0) + trip.total_cents
        for person, cents in calculate_trip(trip.items, trip.paid_by).shares.items():
            shares[person] = shares.get(person, 0) + cents
        for item in trip.items:
            key = item.name.lower()
            display_names.setdefault(key, item.name)
            item_totals[key] = item_totals.get(key, 0) + item.price_cents

    top = sorted(item_totals.items(), key=lambda pair: (-pair[1], pair[0]))[:TOP_ITEMS]
    return SpendingStats(
        trip_count=len(trips),
        total_cents=sum(trip.total_cents for trip in trips),
        paid_by=_biggest_first(paid_by),
        shares=_biggest_first(shares),
        top_items=[(display_names[key], cents) for key, cents in top],
    )


def _biggest_first(amounts: dict[int, int]) -> dict[int, int]:
    return dict(sorted(amounts.items(), key=lambda pair: (-pair[1], pair[0])))
