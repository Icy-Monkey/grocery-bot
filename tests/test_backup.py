"""Tests for storage/backup.py."""

from storage.backup import backup_database
from storage.store import Storage


def test_backup_is_a_full_working_copy(tmp_path):
    db = tmp_path / "grocery.db"
    original = Storage.open(db)
    group = original.get_or_create_group(1)
    jackson = original.add_person(group, "Jackson", 1001)
    original.close()

    backup = backup_database(db, tmp_path / "backups", keep=10)

    copy = Storage.open(backup)
    assert copy.list_people(group) == [jackson]
    copy.close()


def test_only_the_newest_backups_are_kept(tmp_path):
    db = tmp_path / "grocery.db"
    Storage.open(db).close()

    made = [backup_database(db, tmp_path / "backups", keep=3) for _ in range(5)]

    remaining = sorted((tmp_path / "backups").glob("*.db"))
    assert remaining == made[-3:]


def test_nothing_to_back_up(tmp_path):
    assert backup_database(tmp_path / "missing.db", tmp_path / "backups", keep=10) is None


def test_keep_zero_turns_backups_off(tmp_path):
    db = tmp_path / "grocery.db"
    Storage.open(db).close()

    assert backup_database(db, tmp_path / "backups", keep=0) is None
    assert not (tmp_path / "backups").exists()
