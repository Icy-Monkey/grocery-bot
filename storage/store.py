"""The storage interface: the only way the rest of the app reads or saves data.

Nothing outside storage/ should know that SQLite exists. Methods take and
return plain Python values and core/ data types, never database rows.
"""

import sqlite3
from pathlib import Path

from core.models import Person
from storage.database import connect, migrate


class Storage:
    """Saves and loads groups and people."""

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

    def find_person_by_discord_id(self, group_id: int, discord_user_id: int) -> Person | None:
        row = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ? AND discord_user_id = ?",
            (group_id, discord_user_id),
        ).fetchone()
        return _to_person(row) if row else None

    def find_person_by_name(self, group_id: int, display_name: str) -> Person | None:
        """Find someone by name, ignoring upper/lower case."""
        row = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ? AND display_name = ? COLLATE NOCASE",
            (group_id, display_name),
        ).fetchone()
        return _to_person(row) if row else None

    def list_people(self, group_id: int) -> list[Person]:
        """Everyone in the group, in the order they joined."""
        rows = self._connection.execute(
            "SELECT * FROM people WHERE group_id = ? ORDER BY id", (group_id,)
        ).fetchall()
        return [_to_person(row) for row in rows]


def _to_person(row: sqlite3.Row) -> Person:
    """Convert a database row into a Person, so callers never see SQLite rows."""
    return Person(
        id=row["id"],
        display_name=row["display_name"],
        discord_user_id=row["discord_user_id"],
    )
