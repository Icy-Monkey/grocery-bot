"""Copying the database file to a backups folder, keeping the newest few.

Uses SQLite's own backup feature, which makes a consistent copy even if the
database is being written to, unlike copying the file directly.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def backup_database(db_path: str | Path, backup_dir: str | Path, keep: int) -> Path | None:
    """Copy the database into backup_dir and delete all but the newest `keep` copies.

    Returns the new backup's path, or None if there was nothing to back up
    (no database yet, or keep is 0, which turns backups off).
    """
    db_path, backup_dir = Path(db_path), Path(backup_dir)
    if keep <= 0 or not db_path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    target = backup_dir / f"{db_path.stem}-{stamp}.db"
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()

    _delete_old_backups(backup_dir, db_path.stem, keep)
    return target


def _delete_old_backups(backup_dir: Path, stem: str, keep: int) -> None:
    """Timestamps in the names sort oldest first, so delete from the front."""
    backups = sorted(backup_dir.glob(f"{stem}-*.db"))
    for old in backups[:-keep]:
        old.unlink()
