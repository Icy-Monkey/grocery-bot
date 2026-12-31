"""Tests for storage/: migrations, groups and people. Each test uses a temporary database."""

import sqlite3

import pytest

from core.models import SplitType
from storage.database import MIGRATIONS_DIR, connect, migrate, schema_version
from storage.store import Storage

GUILD_ID = 111222333444555666  # a made-up Discord server ID
USER_ID = 999888777666555444  # a made-up Discord user ID
LATEST = max(int(path.name.split("_")[0]) for path in MIGRATIONS_DIR.glob("*.sql"))


# --- Migrations ---


def test_migrate_creates_all_tables(db_path):
    connection = connect(db_path)
    migrate(connection)

    tables = {
        row["name"]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"groups", "people", "items", "item_splits", "trips", "debts"} <= tables
    assert schema_version(connection) == LATEST


def test_migrate_twice_changes_nothing(db_path):
    connection = connect(db_path)
    migrate(connection)
    migrate(connection)  # would crash with "table already exists" if it reran 001

    assert schema_version(connection) == LATEST


def test_upgrading_an_old_database_keeps_its_data(db_path, tmp_path, monkeypatch):
    """A database made before migration 002 gets upgraded on the next start."""
    only_001 = tmp_path / "old_migrations"
    only_001.mkdir()
    (only_001 / "001_initial.sql").write_text((MIGRATIONS_DIR / "001_initial.sql").read_text())
    monkeypatch.setattr("storage.database.MIGRATIONS_DIR", only_001)
    old = Storage.open(db_path)
    group = old.get_or_create_group(GUILD_ID)
    old._connection.execute(
        "INSERT INTO people (group_id, discord_user_id, display_name) VALUES (?, ?, ?)",
        (group, USER_ID, "Jackson"),
    )
    old._connection.commit()
    old.close()
    monkeypatch.undo()  # back to the real migrations folder

    upgraded = Storage.open(db_path)

    assert schema_version(upgraded._connection) == LATEST
    [jackson] = upgraded.list_people(group)
    assert (jackson.display_name, jackson.has_left) == ("Jackson", False)
    upgraded.close()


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


# --- Items ---


@pytest.fixture
def group_with_people(storage):
    """A group with Jackson (real) and Sam (pretend). Returns (group, jackson, sam)."""
    group = storage.get_or_create_group(GUILD_ID)
    jackson = storage.add_person(group, "Jackson", USER_ID)
    sam = storage.add_person(group, "Sam")
    return group, jackson, sam


def test_add_item_and_read_it_back(storage, group_with_people):
    group, jackson, sam = group_with_people

    milk = storage.add_item(group, "milk", 399, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id])

    assert milk.name == "milk"
    assert milk.price_cents == 399
    assert milk.split_among == (jackson.id, sam.id)
    assert storage.open_items(group) == [milk]


def test_item_price_can_start_empty_and_be_set(storage, group_with_people):
    group, jackson, _ = group_with_people
    eggs = storage.add_item(group, "eggs", None, SplitType.ME, jackson.id, [jackson.id])

    storage.set_item_price(eggs.id, 429)

    assert storage.get_item(eggs.id).price_cents == 429


def test_an_item_can_be_renamed(storage, group_with_people):
    group, jackson, _ = group_with_people
    milk = storage.add_item(group, "milk", None, SplitType.ME, jackson.id, [jackson.id])

    storage.rename_item(milk.id, "Lactaid 2% milk")

    assert storage.get_item(milk.id).name == "Lactaid 2% milk"


def test_remove_item_also_removes_its_splits(storage, group_with_people):
    group, jackson, sam = group_with_people
    chips = storage.add_item(group, "chips", None, SplitType.ME, jackson.id, [jackson.id])

    storage.remove_item(chips.id)

    assert storage.open_items(group) == []
    leftover = storage._connection.execute("SELECT COUNT(*) FROM item_splits").fetchone()[0]
    assert leftover == 0


def test_late_joiner_is_added_only_to_everyone_items(storage, group_with_people):
    group, jackson, sam = group_with_people
    milk = storage.add_item(group, "milk", None, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id])
    storage.add_item(group, "chips", None, SplitType.ME, jackson.id, [jackson.id])
    alex = storage.add_person(group, "Alex")

    added_to = storage.add_to_everyone_items(group, alex.id)

    assert [item.id for item in added_to] == [milk.id]
    assert storage.get_item(milk.id).split_among == (jackson.id, sam.id, alex.id)


def test_change_and_shrink_a_split(storage, group_with_people):
    group, jackson, sam = group_with_people
    pizza = storage.add_item(group, "pizza", None, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id])

    storage.remove_from_split(pizza.id, sam.id)
    assert storage.get_item(pizza.id).split_among == (jackson.id,)

    storage.set_item_split(pizza.id, SplitType.PEOPLE, [sam.id])
    changed = storage.get_item(pizza.id)
    assert changed.split_type is SplitType.PEOPLE
    assert changed.split_among == (sam.id,)


def test_database_refuses_bad_prices(storage, group_with_people):
    group, jackson, _ = group_with_people
    with pytest.raises(sqlite3.IntegrityError):
        storage.add_item(group, "free?", 0, SplitType.ME, jackson.id, [jackson.id])


# --- Trips and debts ---


def test_create_trip_takes_items_off_the_list_and_saves_debts(storage, group_with_people):
    group, jackson, sam = group_with_people
    milk = storage.add_item(group, "milk", 1000, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id])

    trip = storage.create_trip(group, sam.id, 1000, [milk.id], {jackson.id: 500})

    assert storage.open_items(group) == []
    assert [item.id for item in trip.items] == [milk.id]
    assert [(d.debtor_id, d.creditor_id, d.amount_cents) for d in trip.debts] == [(jackson.id, sam.id, 500)]
    assert storage.last_trip(group) == trip


def test_delete_trip_puts_items_back(storage, group_with_people):
    group, jackson, sam = group_with_people
    milk = storage.add_item(group, "milk", 1000, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id])
    trip = storage.create_trip(group, sam.id, 1000, [milk.id], {jackson.id: 500})

    storage.delete_trip(trip.id)

    assert [item.id for item in storage.open_items(group)] == [milk.id]
    assert storage.last_trip(group) is None
    assert storage.unsettled_debts(group) == []


def test_settle_marks_debts_both_ways_only_between_the_two(storage, group_with_people):
    group, jackson, sam = group_with_people
    alex = storage.add_person(group, "Alex")
    milk = storage.add_item(group, "milk", 900, SplitType.EVERYONE, jackson.id, [jackson.id, sam.id, alex.id])
    storage.create_trip(group, sam.id, 900, [milk.id], {jackson.id: 300, alex.id: 300})
    eggs = storage.add_item(group, "eggs", 400, SplitType.PEOPLE, jackson.id, [sam.id])
    storage.create_trip(group, jackson.id, 400, [eggs.id], {sam.id: 400})

    marked = storage.settle_debts_between(group, jackson.id, sam.id)

    assert marked == 2  # Jackson -> Sam and Sam -> Jackson
    remaining = storage.unsettled_debts(group)
    assert [(d.debtor_id, d.creditor_id) for d in remaining] == [(alex.id, sam.id)]


def test_database_refuses_a_debt_to_yourself(storage, group_with_people):
    group, jackson, _ = group_with_people
    milk = storage.add_item(group, "milk", 100, SplitType.ME, jackson.id, [jackson.id])
    with pytest.raises(sqlite3.IntegrityError):
        storage.create_trip(group, jackson.id, 100, [milk.id], {jackson.id: 100})
    assert storage.last_trip(group) is None  # the failed trip was rolled back completely



# --- Leaving ---


def test_left_people_are_hidden_but_kept(storage, group_with_people):
    group, jackson, sam = group_with_people

    storage.mark_left(sam.id)

    assert storage.list_people(group) == [jackson]
    assert [p.display_name for p in storage.list_people(group, include_left=True)] == ["Jackson", "Sam"]
    assert storage.find_person_by_name(group, "Sam") is None
    assert storage.find_person_by_discord_id(group, USER_ID) == jackson


def test_rejoin_brings_back_the_same_person(storage, group_with_people):
    group, jackson, _ = group_with_people
    storage.mark_left(jackson.id)
    assert storage.find_person_by_discord_id(group, USER_ID) is None

    back = storage.rejoin(jackson.id, "Jacks")

    assert back.id == jackson.id and back.display_name == "Jacks" and not back.has_left


def test_add_items_is_all_or_nothing(storage, group_with_people):
    group, jackson, _ = group_with_people

    with pytest.raises(sqlite3.IntegrityError):
        # The second split points at a person who doesn't exist, so nothing is saved.
        storage.add_items(group, ["milk", "eggs"], None, SplitType.PEOPLE, jackson.id, [jackson.id, 999])

    assert storage.open_items(group) == []


# --- Paybacks ---


def test_payments_are_saved_and_cleared_by_settle(storage, group_with_people):
    group, jackson, sam = group_with_people
    milk = storage.add_item(group, "milk", 1000, SplitType.PEOPLE, sam.id, [jackson.id])
    storage.create_trip(group, sam.id, 1000, [milk.id], {jackson.id: 1000})

    payment = storage.add_payment(group, jackson.id, sam.id, 400)

    assert storage.unsettled_payments(group) == [payment]
    assert storage.settle_debts_between(group, jackson.id, sam.id) == 2  # 1 debt + 1 payback
    assert storage.unsettled_payments(group) == []


def test_database_refuses_paying_yourself(storage, group_with_people):
    group, jackson, _ = group_with_people
    with pytest.raises(sqlite3.IntegrityError):
        storage.add_payment(group, jackson.id, jackson.id, 100)


def test_last_prices_come_from_the_latest_trip(storage, group_with_people):
    group, jackson, _ = group_with_people
    first = storage.add_item(group, "Milk", 399, SplitType.ME, jackson.id, [jackson.id])
    storage.create_trip(group, jackson.id, 399, [first.id], {})
    second = storage.add_item(group, "milk", 429, SplitType.ME, jackson.id, [jackson.id])
    storage.create_trip(group, jackson.id, 429, [second.id], {})
    storage.add_item(group, "eggs", 300, SplitType.ME, jackson.id, [jackson.id])  # not bought yet

    assert storage.last_prices(group) == {"milk": 429}


# --- Reminders ---


def test_reminder_settings_round_trip(storage, group_with_people):
    from datetime import datetime, timezone

    from core.reminders import ReminderSchedule

    group, *_ = group_with_people
    storage.set_reminder(group, 777, 6, 18, "America/New_York", "2026-12-20T10:00:00Z")
    storage.set_reminder(group, 888, 0, 9, "UTC", "2026-12-20T11:00:00Z")  # change replaces

    [reminder] = storage.all_reminders()
    assert reminder.channel_id == 888
    assert reminder.schedule == ReminderSchedule(weekday=0, hour=9, timezone="UTC")
    assert reminder.last_sent == datetime(2026, 12, 20, 11, tzinfo=timezone.utc)

    storage.mark_reminder_sent(group, "2026-12-21T09:00:00Z")
    assert storage.get_reminder(group).last_sent.day == 21
    assert storage.delete_reminder(group) and storage.get_reminder(group) is None
    assert not storage.delete_reminder(group)


def test_database_refuses_bad_reminder_times(storage, group_with_people):
    group, *_ = group_with_people
    with pytest.raises(sqlite3.IntegrityError):
        storage.set_reminder(group, 1, 7, 18, "UTC", "2026-12-20T10:00:00Z")
    with pytest.raises(sqlite3.IntegrityError):
        storage.set_reminder(group, 1, 6, 24, "UTC", "2026-12-20T10:00:00Z")
