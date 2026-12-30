"""Create a demo database with realistic data, to try the dashboard.

    python3 -m dashboard.demo demo.db
    python3 -m dashboard --db demo.db

Never touches the bot's real database: it refuses to overwrite an existing file.
Data is written with grocery-bot's own code, exactly as the bot would.
"""

import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dashboard.__main__ import DEFAULT_BOT_DIR
from dashboard.data import use_grocery_bot

ITEMS = [
    ("milk", 389), ("eggs", 499), ("bread", 349), ("bananas", 199), ("coffee", 1299),
    ("pasta", 229), ("rice", 599), ("chicken", 1099), ("spinach", 399), ("cheese", 649),
    ("yogurt", 549), ("apples", 599), ("olive oil", 1149), ("tortillas", 379), ("salsa", 449),
]
PERSONAL = [("chips", 429), ("energy drinks", 899), ("ice cream", 599), ("protein bars", 1499)]


def build_demo(path: Path, today: date, seed: int = 7) -> None:
    from services.grocery import GroceryService, PersonRef, SplitRequest
    from storage.store import Storage

    rng = random.Random(seed)
    storage = Storage.open(path)
    service = GroceryService(storage)
    group = service.group_for_server(123456789)
    people = [service.join(group, 1001, "Jackson").person]
    people += [service.join_as(group, name).person for name in ("Sam", "Alex", "Jordan")]

    start = today - timedelta(weeks=11, days=today.weekday())
    day = start
    while day <= today:
        adder = rng.choice(people)
        for name, cents in rng.sample(ITEMS, rng.randint(3, 7)):
            price = max(1, cents + rng.randint(-60, 60))
            service.add_items(group, adder, [name], price, SplitRequest())
        if rng.random() < 0.7:
            name, cents = rng.choice(PERSONAL)
            service.add_items(group, rng.choice(people), [name], cents, SplitRequest(everyone=False, include_me=True))
        report = service.record_payment(group, rng.choice(people))
        storage._connection.execute(
            "UPDATE trips SET created_at = ? WHERE id = ?", (f"{day.isoformat()}T18:00:00Z", report.trip.id)
        )
        storage._connection.commit()
        # Some paying back along the way.
        for balance in service.balances(group).balances:
            debtor = next(p for p in people if p.id == balance.debtor_id)
            creditor = next(p for p in people if p.id == balance.creditor_id)
            roll = rng.random()
            if roll < 0.25:
                service.settle(group, debtor, PersonRef(name=creditor.display_name))
            elif roll < 0.45:
                amount = rng.randint(1, balance.amount_cents)
                service.payback(group, debtor, PersonRef(name=creditor.display_name), amount)
        day += timedelta(days=rng.choice([4, 5, 7, 8]))

    # An open list for this week, with a couple of prices still missing.
    service.add_items(group, people[0], ["milk", "eggs", "coffee"], None, SplitRequest())
    service.add_items(group, people[1], ["chips"], 429, SplitRequest(everyone=False, include_me=True))
    service.set_price(group, people[0], "eggs", 512)
    storage.close()


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 -m dashboard.demo <new-database-file>")
    path = Path(sys.argv[1])
    if path.exists():
        sys.exit(f"{path} already exists. Pick a new file name (this never overwrites a database).")
    use_grocery_bot(DEFAULT_BOT_DIR)
    build_demo(path, datetime.now(timezone.utc).date())  # UTC, like the dashboard
    print(f"Demo database written to {path}. View it with: python3 -m dashboard --db {path}")


if __name__ == "__main__":
    main()
