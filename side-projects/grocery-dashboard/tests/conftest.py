"""Shared test setup: grocery-bot importable, plus a realistic test database.

The database is written with grocery-bot's own Storage and GroceryService (as
the bot would), then the dashboard reads it read-only.
"""

import os
from datetime import date
from pathlib import Path

import pytest

from dashboard.data import use_grocery_bot

# Default: the grocery-bot repo this folder lives in (three folders up).
BOT_DIR = Path(os.environ.get("GROCERY_BOT_DIR", Path(__file__).resolve().parents[3]))
use_grocery_bot(BOT_DIR)

from services.grocery import GroceryService, PersonRef, SplitRequest  # noqa: E402
from storage.store import Storage  # noqa: E402

SERVER_ID = 555
TODAY = date(2026, 12, 20)  # a Sunday; the week starts Monday Dec 14


@pytest.fixture
def db_path(tmp_path):
    """A database with three roommates, three trips over three weeks, a payback, and an open list."""
    path = tmp_path / "grocery.db"
    storage = Storage.open(path)
    service = GroceryService(storage)
    group = service.group_for_server(SERVER_ID)
    jackson = service.join(group, 1001, "Jackson").person
    sam = service.join_as(group, "Sam").person
    service.join_as(group, "Alex")

    def trip(payer, items, when):
        for name, cents, split in items:
            service.add_items(group, jackson, [name], cents, split)
        report = service.record_payment(group, payer)
        storage._connection.execute("UPDATE trips SET created_at = ? WHERE id = ?", (when, report.trip.id))
        storage._connection.commit()

    everyone = SplitRequest()
    only_me = SplitRequest(everyone=False, include_me=True)
    trip(sam, [("milk", 1000, everyone), ("<b>chips</b>", 350, only_me)], "2026-11-30T18:00:00Z")
    trip(jackson, [("eggs", 600, everyone)], "2026-12-08T18:00:00Z")
    trip(sam, [("milk", 1200, everyone)], "2026-12-15T18:00:00Z")
    service.payback(group, jackson, PersonRef(name="Sam"), 100)
    service.add_items(group, jackson, ["milk"], None, everyone)  # unpriced, has a last price
    service.add_items(group, jackson, ["bread"], 399, everyone)
    storage.close()
    return path
