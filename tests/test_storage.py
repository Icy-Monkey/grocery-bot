"""Tests for storage/: migrations, groups and people. Each test uses a temporary database."""

import sqlite3

import pytest

from storage.database import connect, migrate, schema_version
from storage.store import Storage

GUILD_ID = 111222333444555666  # a made-up Discord server ID
USER_ID = 999888777666555444  # a made-up Discord user ID


# --- Migrations ---


def test_migrate_creates_all_tables(db_path):
    connection = connect(db_path)
    migrate(connection)

    tables = {
        row["name"]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"groups", "people", "items", "item_splits", "trips", "debts"} <= tables
    assert schema_version(connection) == 1


def test_migrate_twice_changes_nothing(db_path):
    connection = connect(db_path)
    migrate(connection)
    migrate(connection)  # would crash with "table already exists" if it reran 001

    assert schema_version(connection) == 1


def test_failed_migration_changes_nothing(db_path, tmp_path, monkeypatch):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_good_then_bad.sql").write_text(
        "CREATE TABLE fruit (id INTEGER);\n"
        "THIS IS NOT VALID SQL;\n"
    )
    monkeypatch.setattr("storage.database.MIGRATIONS_DIR", migrations)
    connection = connect(db_path)

    with pytest.raises(sqlite3.Error):
        migrate(connection)

    tables = [row["name"] for row in connection.execute("SELECT name FROM sqlite_master")]
    assert tables == []  # the fruit table was rolled back too
    assert schema_version(connection) == 0


def test_foreign_keys_are_enforced(storage):
    with pytest.raises(sqlite3.IntegrityError):
        storage.add_person(group_id=12345, display_name="Nobody")  # no such group


# --- Groups ---


def test_same_server_always_gets_same_group(storage):
    first = storage.get_or_create_group(GUILD_ID)
    second = storage.get_or_create_group(GUILD_ID)

    assert first == second


# --- People ---


def test_add_and_find_person(storage):
    group = storage.get_or_create_group(GUILD_ID)
    added = storage.add_person(group, "Jackson", USER_ID)

    assert storage.find_person_by_discord_id(group, USER_ID) == added
    assert storage.find_person_by_name(group, "jackson") == added  # case doesn't matter
    assert not added.is_pretend


def test_same_discord_user_cannot_join_twice(storage):
    group = storage.get_or_create_group(GUILD_ID)
    storage.add_person(group, "Jackson", USER_ID)

    with pytest.raises(sqlite3.IntegrityError):
        storage.add_person(group, "Jackson again", USER_ID)


def test_many_pretend_people_allowed(storage):
    group = storage.get_or_create_group(GUILD_ID)
    sam = storage.add_person(group, "Sam")
    alex = storage.add_person(group, "Alex")

    assert sam.is_pretend and alex.is_pretend
    assert storage.list_people(group) == [sam, alex]  # in the order they joined


def test_people_survive_a_restart(db_path):
    """Spec task 3's 'done when': people are still there after the bot restarts."""
    first_run = Storage.open(db_path)
    group = first_run.get_or_create_group(GUILD_ID)
    jackson = first_run.add_person(group, "Jackson", USER_ID)
    first_run.close()

    second_run = Storage.open(db_path)  # like starting the bot again

    assert second_run.list_people(group) == [jackson]
    second_run.close()
