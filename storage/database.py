"""Opening the SQLite database and keeping its tables up to date (migrations).

See docs/decisions/0004-data-model.md for how migrations work.
"""

import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the database file (creating it if needed) with our standard settings."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # rows can be read by column name: row["name"]
    connection.execute("PRAGMA foreign_keys = ON")  # SQLite ignores foreign keys without this
    return connection


def schema_version(connection: sqlite3.Connection) -> int:
    """The number of the last migration applied (0 for a brand-new database)."""
    return connection.execute("PRAGMA user_version").fetchone()[0]


def migrate(connection: sqlite3.Connection) -> None:
    """Apply, in order, every migration file newer than the database's version.

    Each file runs inside one transaction together with the version update,
    so a migration either fully happens or doesn't happen at all.
    """
    current = schema_version(connection)
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        number = int(path.name.split("_")[0])
        if number <= current:
            continue
        script = f"BEGIN;\n{path.read_text()}\nPRAGMA user_version = {number};\nCOMMIT;"
        try:
            connection.executescript(script)
        except sqlite3.Error:
            connection.rollback()
            raise
