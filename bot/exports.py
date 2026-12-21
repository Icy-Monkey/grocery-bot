"""Building downloadable files from service results (no math: shares come from core/)."""

import csv
import io
from collections.abc import Sequence

from services.grocery import TripReport

CSV_COLUMNS = ["date", "trip", "paid_by", "item", "item_price", "person", "share"]


def trips_csv(reports: Sequence[TripReport]) -> bytes:
    """One row per person per item: easy to filter and total in any spreadsheet."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for report in reports:
        trip, people = report.trip, report.people
        payer = people[trip.paid_by].display_name if trip.paid_by in people else "?"
        for item in trip.items:
            for person_id, cents in report.breakdown.item_shares[item.id].items():
                person = people[person_id].display_name if person_id in people else "?"
                writer.writerow([
                    trip.created_at[:10], trip.id, payer, item.name,
                    _plain_amount(item.price_cents), person, _plain_amount(cents),
                ])
    return buffer.getvalue().encode("utf-8")


def _plain_amount(cents: int) -> str:
    """429 -> '4.29': a number spreadsheets understand, computed without floats."""
    return f"{cents // 100}.{cents % 100:02d}"
