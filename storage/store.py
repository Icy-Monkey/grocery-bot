"""The storage interface: the only way the rest of the app reads or saves data.

Nothing outside storage/ should know that SQLite exists. Methods take and
return plain Python values and core/ data types, never database rows.
"""

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.models import Debt, Item, Payment, Person, SplitType, Trip
from core.reminders import Reminder, ReminderSchedule
from core.store import StoreLocation
from storage.database import connect, migrate

@dataclass(frozen=True)
class NewItem:
    """An item to add, before it has an id."""

    name: str
    price_cents: int | None
    split_type: SplitType
    added_by: int
    split_among: tuple[int, ...]


# Items still on the list have no trip yet.
_OPEN_ITEMS = "items.group_id = ? AND items.trip_id IS NULL"


class Storage:
    """Saves and loads groups, people and items."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    @classmethod
    def open(cls, path: str | Path) -> "Storage":
        """Open the database file and bring its tables up to date."""
        connection = connect(path)
        migrate(connection)
        return cls(connection)

    def close(self) -> None:
        self._connection.close()

    # --- Groups ---

    def get_or_create_group(self, discord_guild_id: int) -> int:
        """Return the id of the group for a Discord server, creating it the first time."""
        with self._connection:
            self._connection.execute(
                "INSERT OR IGNORE INTO groups (discord_guild_id) VALUES (?)",
                (discord_guild_id,),
            )
        row = self._connection.execute(
            "SELECT id FROM groups WHERE discord_guild_id = ?", (discord_guild_id,)
        ).fetchone()
        return row["id"]

    # --- People ---

    def add_person(
        self, group_id: int, display_name: str, discord_user_id: int | None = None
    ) -> Person:
        """Add someone to a group. Leave discord_user_id empty for a pretend person."""
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO people (group_id, discord_user_id, display_name) VALUES (?, ?, ?)",
                (group_id, discord_user_id, display_name),
            )
        return Person(id=cursor.lastrowid, display_name=display_name, discord_user_id=discord_user_id)

    def find_person_by_discord_id(
        self, group_id: int, discord_user_id: int, include_left: bool = False
    ) -> Person | None:
        row = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ? AND discord_user_id = ?"
            + ("" if include_left else " AND left_at IS NULL"),
            (group_id, discord_user_id),
        ).fetchone()
        return _to_person(row) if row else None

    def find_person_by_name(self, group_id: int, display_name: str) -> Person | None:
        """Find a current member by name, ignoring upper/lower case."""
        row = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ? AND display_name = ? COLLATE NOCASE"
            " AND left_at IS NULL",
            (group_id, display_name),
        ).fetchone()
        return _to_person(row) if row else None

    def list_people(self, group_id: int, include_left: bool = False) -> list[Person]:
        """Current members (or everyone who was ever a member), in the order they joined."""
        rows = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ?"
            + ("" if include_left else " AND left_at IS NULL")
            + " ORDER BY id",
            (group_id,),
        ).fetchall()
        return [_to_person(row) for row in rows]

    def mark_left(self, person_id: int) -> None:
        """Record that someone left. Their row stays for past trips and debts."""
        with self._connection:
            self._connection.execute(
                "UPDATE people SET left_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                (person_id,),
            )

    def rejoin(self, person_id: int, display_name: str) -> Person:
        """Bring back someone who left, with their current name."""
        with self._connection:
            self._connection.execute(
                "UPDATE people SET left_at = NULL, display_name = ? WHERE id = ?",
                (display_name, person_id),
            )
        row = self._connection.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
        return _to_person(row)

    # --- Items ---

    def add_item(
        self,
        group_id: int,
        name: str,
        price_cents: int | None,
        split_type: SplitType,
        added_by: int,
        split_among: Sequence[int],
    ) -> Item:
        """Put an item on the list, split among the given people."""
        return self.add_items(group_id, [name], price_cents, split_type, added_by, split_among)[0]

    def add_items(
        self,
        group_id: int,
        names: Sequence[str],
        price_cents: int | None,
        split_type: SplitType,
        added_by: int,
        split_among: Sequence[int],
    ) -> list[Item]:
        """Put several items on the list, all split the same way, in one transaction."""
        return self.add_item_batch(
            group_id, [NewItem(name, price_cents, split_type, added_by, tuple(split_among)) for name in names]
        )

    def add_item_batch(self, group_id: int, new_items: Sequence["NewItem"]) -> list[Item]:
        """Put items on the list in one transaction: all are added, or none."""
        item_ids = []
        with self._connection:
            for new in new_items:
                cursor = self._connection.execute(
                    "INSERT INTO items (group_id, name, price_cents, split_type, added_by)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (group_id, new.name, new.price_cents, new.split_type.value, new.added_by),
                )
                item_ids.append(cursor.lastrowid)
                self._connection.executemany(
                    "INSERT INTO item_splits (item_id, person_id) VALUES (?, ?)",
                    [(cursor.lastrowid, person_id) for person_id in new.split_among],
                )
        return [self.get_item(item_id) for item_id in item_ids]

    def last_prices(self, group_id: int) -> dict[str, int]:
        """The most recent price paid for each item name (lowercase), from past trips."""
        rows = self._connection.execute(
            "SELECT LOWER(name) AS name, price_cents FROM items"
            " WHERE group_id = ? AND trip_id IS NOT NULL AND price_cents IS NOT NULL"
            " ORDER BY trip_id, id",
            (group_id,),
        ).fetchall()
        return {row["name"]: row["price_cents"] for row in rows}  # later trips overwrite earlier

    def rename_person(self, person_id: int, display_name: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE people SET display_name = ? WHERE id = ?", (display_name, person_id)
            )

    def get_item(self, item_id: int) -> Item | None:
        items = self._load_items("items.id = ?", (item_id,))
        return items[0] if items else None

    def open_items(self, group_id: int) -> list[Item]:
        """Everything still on the list, oldest first."""
        return self._load_items(_OPEN_ITEMS, (group_id,))

    def set_item_price(self, item_id: int, price_cents: int) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE items SET price_cents = ? WHERE id = ?", (price_cents, item_id)
            )

    def rename_item(self, item_id: int, name: str) -> None:
        with self._connection:
            self._connection.execute("UPDATE items SET name = ? WHERE id = ?", (name, item_id))

    def remove_item(self, item_id: int) -> None:
        """Delete an item. Its splits go with it (ON DELETE CASCADE)."""
        with self._connection:
            self._connection.execute("DELETE FROM items WHERE id = ?", (item_id,))

    def set_item_split(self, item_id: int, split_type: SplitType, split_among: Sequence[int]) -> None:
        """Replace who shares an item."""
        with self._connection:
            self._connection.execute(
                "UPDATE items SET split_type = ? WHERE id = ?", (split_type.value, item_id)
            )
            self._connection.execute("DELETE FROM item_splits WHERE item_id = ?", (item_id,))
            self._connection.executemany(
                "INSERT INTO item_splits (item_id, person_id) VALUES (?, ?)",
                [(item_id, person_id) for person_id in split_among],
            )

    def remove_from_split(self, item_id: int, person_id: int) -> None:
        with self._connection:
            self._connection.execute(
                "DELETE FROM item_splits WHERE item_id = ? AND person_id = ?", (item_id, person_id)
            )

    def add_to_everyone_items(self, group_id: int, person_id: int) -> list[Item]:
        """Add a late joiner to every 'everyone' item still on the list.

        Returns the items they were added to (decision 0005).
        """
        with self._connection:
            cursor = self._connection.execute(
                "INSERT OR IGNORE INTO item_splits (item_id, person_id)"
                f" SELECT id, ? FROM items WHERE {_OPEN_ITEMS} AND split_type = ?",
                (person_id, group_id, SplitType.EVERYONE.value),
            )
        if cursor.rowcount == 0:
            return []
        return [
            item
            for item in self.open_items(group_id)
            if item.split_type is SplitType.EVERYONE and person_id in item.split_among
        ]

    # --- Trips and debts ---

    def create_trip(
        self,
        group_id: int,
        paid_by: int,
        total_cents: int,
        item_ids: Sequence[int],
        debts: Mapping[int, int],
    ) -> Trip:
        """Record a purchase: the trip, its items (taken off the list) and its debts.

        All in one transaction: either everything is saved or nothing is.
        """
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO trips (group_id, paid_by, total_cents) VALUES (?, ?, ?)",
                (group_id, paid_by, total_cents),
            )
            trip_id = cursor.lastrowid
            self._connection.executemany(
                "UPDATE items SET trip_id = ? WHERE id = ? AND trip_id IS NULL",
                [(trip_id, item_id) for item_id in item_ids],
            )
            self._connection.executemany(
                "INSERT INTO debts (trip_id, debtor_id, creditor_id, amount_cents) VALUES (?, ?, ?, ?)",
                [(trip_id, debtor, paid_by, cents) for debtor, cents in debts.items()],
            )
        return self.get_trip(trip_id)

    def get_trip(self, trip_id: int) -> Trip | None:
        row = self._connection.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if row is None:
            return None
        return Trip(
            id=row["id"],
            paid_by=row["paid_by"],
            total_cents=row["total_cents"],
            created_at=row["created_at"],
            items=tuple(self._load_items("items.trip_id = ?", (trip_id,))),
            debts=tuple(self._load_debts("debts.trip_id = ?", (trip_id,))),
        )

    def last_trip(self, group_id: int) -> Trip | None:
        row = self._connection.execute(
            "SELECT id FROM trips WHERE group_id = ? ORDER BY id DESC LIMIT 1", (group_id,)
        ).fetchone()
        return self.get_trip(row["id"]) if row else None

    def recent_trips(self, group_id: int, limit: int) -> list[Trip]:
        """The group's latest trips, newest first."""
        rows = self._connection.execute(
            "SELECT id FROM trips WHERE group_id = ? ORDER BY id DESC LIMIT ?", (group_id, limit)
        ).fetchall()
        return [self.get_trip(row["id"]) for row in rows]

    def trips_since(self, group_id: int, since: str | None = None) -> list[Trip]:
        """Every trip (or those on/after `since`, a UTC timestamp like '2026-12-01'), oldest first."""
        rows = self._connection.execute(
            "SELECT id FROM trips WHERE group_id = ? AND created_at >= ? ORDER BY id",
            (group_id, since or ""),
        ).fetchall()
        return [self.get_trip(row["id"]) for row in rows]

    def delete_trip(self, trip_id: int) -> None:
        """Undo a purchase: put its items back on the list and delete its debts."""
        with self._connection:
            self._connection.execute("DELETE FROM debts WHERE trip_id = ?", (trip_id,))
            self._connection.execute("UPDATE items SET trip_id = NULL WHERE trip_id = ?", (trip_id,))
            self._connection.execute("DELETE FROM trips WHERE id = ?", (trip_id,))

    def unsettled_debts(self, group_id: int) -> list[Debt]:
        """Every debt in the group that hasn't been paid back, oldest first."""
        return self._load_debts(
            "debts.trip_id IN (SELECT id FROM trips WHERE group_id = ?) AND debts.settled_at IS NULL",
            (group_id,),
        )

    def settle_debts_between(self, group_id: int, person_a: int, person_b: int) -> int:
        """Mark every unpaid debt and payback between two people as settled, both directions.

        Returns how many debts and paybacks were marked.
        """
        now = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
        with self._connection:
            debts = self._connection.execute(
                f"UPDATE debts SET settled_at = {now}"
                " WHERE settled_at IS NULL"
                " AND trip_id IN (SELECT id FROM trips WHERE group_id = ?)"
                " AND ((debtor_id = ? AND creditor_id = ?) OR (debtor_id = ? AND creditor_id = ?))",
                (group_id, person_a, person_b, person_b, person_a),
            )
            payments = self._connection.execute(
                f"UPDATE payments SET settled_at = {now}"
                " WHERE settled_at IS NULL AND group_id = ?"
                " AND ((payer_id = ? AND payee_id = ?) OR (payer_id = ? AND payee_id = ?))",
                (group_id, person_a, person_b, person_b, person_a),
            )
        return debts.rowcount + payments.rowcount

    # --- Paybacks ---

    def add_payment(self, group_id: int, payer_id: int, payee_id: int, amount_cents: int) -> Payment:
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO payments (group_id, payer_id, payee_id, amount_cents) VALUES (?, ?, ?, ?)",
                (group_id, payer_id, payee_id, amount_cents),
            )
        return Payment(cursor.lastrowid, payer_id, payee_id, amount_cents, settled=False)

    def unsettled_payments(self, group_id: int) -> list[Payment]:
        rows = self._connection.execute(
            "SELECT * FROM payments WHERE group_id = ? AND settled_at IS NULL ORDER BY id",
            (group_id,),
        ).fetchall()
        return [
            Payment(row["id"], row["payer_id"], row["payee_id"], row["amount_cents"], settled=False)
            for row in rows
        ]

    # --- Reminders ---

    def set_reminder(
        self, group_id: int, channel_id: int, weekday: int, hour: int, timezone: str, last_sent_at: str
    ) -> None:
        """Turn on (or change) a group's weekly reminder."""
        with self._connection:
            self._connection.execute(
                "INSERT INTO reminders (group_id, channel_id, weekday, hour, timezone, last_sent_at)"
                " VALUES (?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (group_id) DO UPDATE SET channel_id = excluded.channel_id,"
                " weekday = excluded.weekday, hour = excluded.hour, timezone = excluded.timezone,"
                " last_sent_at = excluded.last_sent_at",
                (group_id, channel_id, weekday, hour, timezone, last_sent_at),
            )

    def save_kroger_login(self, person_id: int, refresh_token: str, linked_at: str) -> None:
        """Remember (or replace) a person's Kroger login for their cart."""
        with self._connection:
            self._connection.execute(
                "INSERT INTO kroger_logins (person_id, refresh_token, linked_at) VALUES (?, ?, ?)"
                " ON CONFLICT (person_id) DO UPDATE SET refresh_token = excluded.refresh_token,"
                " linked_at = excluded.linked_at",
                (person_id, refresh_token, linked_at),
            )

    def kroger_login(self, person_id: int) -> str | None:
        """A person's saved Kroger refresh token, or None if they haven't linked Kroger."""
        row = self._connection.execute(
            "SELECT refresh_token FROM kroger_logins WHERE person_id = ?", (person_id,)
        ).fetchone()
        return row["refresh_token"] if row else None

    def delete_kroger_login(self, person_id: int) -> bool:
        """Forget a person's Kroger login. True if there was one."""
        with self._connection:
            cursor = self._connection.execute("DELETE FROM kroger_logins WHERE person_id = ?", (person_id,))
        return cursor.rowcount > 0

    def delete_reminder(self, group_id: int) -> bool:
        with self._connection:
            cursor = self._connection.execute("DELETE FROM reminders WHERE group_id = ?", (group_id,))
        return cursor.rowcount > 0

    def set_store(self, group_id: int, store: StoreLocation) -> None:
        """Remember (or change) the store a group shops at."""
        with self._connection:
            self._connection.execute(
                "INSERT INTO group_stores (group_id, location_id, chain, name, address) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (group_id) DO UPDATE SET location_id = excluded.location_id,"
                " chain = excluded.chain, name = excluded.name, address = excluded.address",
                (group_id, store.location_id, store.chain, store.name, store.address),
            )

    def get_store(self, group_id: int) -> StoreLocation | None:
        row = self._connection.execute("SELECT * FROM group_stores WHERE group_id = ?", (group_id,)).fetchone()
        return _to_store(row) if row else None

    def get_reminder(self, group_id: int) -> Reminder | None:
        row = self._connection.execute(
            "SELECT * FROM reminders WHERE group_id = ?", (group_id,)
        ).fetchone()
        return _to_reminder(row) if row else None

    def all_reminders(self) -> list[Reminder]:
        rows = self._connection.execute("SELECT * FROM reminders ORDER BY group_id").fetchall()
        return [_to_reminder(row) for row in rows]

    def mark_reminder_sent(self, group_id: int, sent_at: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE reminders SET last_sent_at = ? WHERE group_id = ?", (sent_at, group_id)
            )

    def _load_debts(self, condition: str, params: tuple) -> list[Debt]:
        """Load debts matching a WHERE condition (a fixed string from this file)."""
        rows = self._connection.execute(
            f"SELECT * FROM debts WHERE {condition} ORDER BY debts.id", params
        ).fetchall()
        return [
            Debt(
                id=row["id"],
                trip_id=row["trip_id"],
                debtor_id=row["debtor_id"],
                creditor_id=row["creditor_id"],
                amount_cents=row["amount_cents"],
                settled=row["settled_at"] is not None,
            )
            for row in rows
        ]

    def _load_items(self, condition: str, params: tuple) -> list[Item]:
        """Load items matching a WHERE condition, with who shares each one.

        `condition` is always one of this file's own fixed strings, never user
        input; user values only ever go in `params` as ? placeholders.
        """
        rows = self._connection.execute(
            f"SELECT * FROM items WHERE {condition} ORDER BY items.id", params
        ).fetchall()
        splits: dict[int, list[int]] = {row["id"]: [] for row in rows}
        split_rows = self._connection.execute(
            "SELECT item_splits.item_id, item_splits.person_id FROM item_splits"
            f" JOIN items ON items.id = item_splits.item_id WHERE {condition}"
            " ORDER BY item_splits.person_id",
            params,
        ).fetchall()
        for split in split_rows:
            splits[split["item_id"]].append(split["person_id"])
        return [_to_item(row, splits[row["id"]]) for row in rows]


def _to_store(row: sqlite3.Row) -> StoreLocation:
    return StoreLocation(row["location_id"], row["chain"], row["name"], row["address"])


def _to_reminder(row: sqlite3.Row) -> Reminder:
    last = row["last_sent_at"]
    return Reminder(
        group_id=row["group_id"],
        channel_id=row["channel_id"],
        schedule=ReminderSchedule(weekday=row["weekday"], hour=row["hour"], timezone=row["timezone"]),
        last_sent=datetime.fromisoformat(last.replace("Z", "+00:00")) if last else None,
    )


def _to_item(row: sqlite3.Row, split_among: list[int]) -> Item:
    return Item(
        id=row["id"],
        name=row["name"],
        price_cents=row["price_cents"],
        split_type=SplitType(row["split_type"]),
        added_by=row["added_by"],
        split_among=tuple(split_among),
        trip_id=row["trip_id"],
    )


def _to_person(row: sqlite3.Row) -> Person:
    """Convert a database row into a Person, so callers never see SQLite rows."""
    return Person(
        id=row["id"],
        display_name=row["display_name"],
        discord_user_id=row["discord_user_id"],
        has_left=row["left_at"] is not None,
    )
