"""Tests for paying: /paid, /trip and /undo-paid use cases (temporary database, no Discord)."""

import pytest

from core.errors import GroceryError
from services.grocery import PersonRef, SplitRequest

SERVER_ID = 111222333444555666


@pytest.fixture
def group(service):
    return service.group_for_server(SERVER_ID)


@pytest.fixture
def people(service, group):
    """Jackson, Sam and Alex, joined in that order."""
    jackson = service.join(group, 1001, "Jackson").person
    sam = service.join_as(group, "Sam").person
    alex = service.join_as(group, "Alex").person
    return jackson, sam, alex


def test_worked_example_end_to_end(service, group, people):
    """Spec section 4, through the service and a real (temporary) database."""
    jackson, sam, alex = people
    service.add_items(group, jackson, ["milk"], 1000, SplitRequest())

    report = service.record_payment(group, payer=sam)

    debts = {(d.debtor_id, d.creditor_id): d.amount_cents for d in report.trip.debts}
    assert debts == {(jackson.id, sam.id): 334, (alex.id, sam.id): 333}
    assert service.shopping_list(group).items == ()  # a fresh list


def test_paid_refuses_unpriced_items_and_changes_nothing(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], None, SplitRequest())

    with pytest.raises(GroceryError, match="Milk has no price yet"):
        service.record_payment(group, payer=sam)

    assert len(service.shopping_list(group).items) == 1
    with pytest.raises(GroceryError, match="No trips yet"):
        service.last_trip(group)


def test_last_trip_report_matches_saved_debts(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 1000, SplitRequest())
    paid = service.record_payment(group, payer=sam)

    report = service.last_trip(group)

    assert report.trip == paid.trip
    saved = {d.debtor_id: d.amount_cents for d in report.trip.debts}
    assert report.breakdown.debts == saved


def test_undo_puts_items_back_and_removes_debts(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 1000, SplitRequest())
    service.record_payment(group, payer=sam)

    service.undo_last_payment(group)

    assert [item.name for item in service.shopping_list(group).items] == ["milk"]
    with pytest.raises(GroceryError, match="No trips yet"):
        service.last_trip(group)


# --- Balances and settling ---


def test_balances_net_across_trips(service, group, people):
    """Sam owes Jackson $10, Jackson owes Sam $4: Sam owes Jackson $6."""
    jackson, sam, _ = people
    only_sam = SplitRequest(everyone=False, people=(PersonRef(name="Sam"),))
    only_jackson = SplitRequest(everyone=False, include_me=True)
    service.add_items(group, jackson, ["steak"], 1000, only_sam)
    service.record_payment(group, payer=jackson)
    service.add_items(group, jackson, ["soap"], 400, only_jackson)
    service.record_payment(group, payer=sam)

    report = service.balances(group)

    assert [(b.debtor_id, b.creditor_id, b.amount_cents) for b in report.balances] == [
        (sam.id, jackson.id, 600)
    ]


def test_settle_clears_both_directions(service, group, people):
    jackson, sam, alex = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)

    result = service.settle(group, jackson, PersonRef(name="Sam"))

    assert result.other == sam
    assert (result.balance.debtor_id, result.balance.amount_cents) == (jackson.id, 300)
    remaining = service.balances(group).balances
    assert [(b.debtor_id, b.creditor_id) for b in remaining] == [(alex.id, sam.id)]


def test_settle_when_nothing_is_owed(service, group, people):
    jackson, *_ = people
    with pytest.raises(GroceryError, match="already square"):
        service.settle(group, jackson, PersonRef(name="Sam"))


def test_cannot_settle_with_yourself(service, group, people):
    jackson, *_ = people
    with pytest.raises(GroceryError, match="yourself"):
        service.settle(group, jackson, PersonRef(name="Jackson"))


def test_undo_is_refused_after_settling(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)
    service.settle(group, jackson, PersonRef(name="Sam"))

    with pytest.raises(GroceryError, match="already settled"):
        service.undo_last_payment(group)


def test_history_newest_first(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 1000, SplitRequest())
    first = service.record_payment(group, payer=sam).trip
    service.add_items(group, jackson, ["eggs"], 600, SplitRequest())
    second = service.record_payment(group, payer=jackson).trip

    report = service.history(group)

    assert [trip.id for trip in report.trips] == [second.id, first.id]
    assert service.history(group, limit=1).trips == (second,)


def test_history_when_there_are_no_trips(service, group, people):
    with pytest.raises(GroceryError, match="No trips yet"):
        service.history(group)


# --- Leaving ---


def test_leave_removes_you_from_open_items(service, group, people):
    jackson, sam, alex = people
    service.add_items(group, jackson, ["milk"], None, SplitRequest())

    result = service.leave(group, sam)

    assert [item.name for item in result.removed_from] == ["milk"]
    assert service.shopping_list(group).items[0].split_among == (jackson.id, alex.id)
    assert [p.display_name for p in service.people(group)] == ["Jackson", "Alex"]


def test_cannot_leave_while_owing_or_owed(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)

    with pytest.raises(GroceryError, match="Settle up first"):
        service.leave(group, sam)  # Sam is owed money
    with pytest.raises(GroceryError, match="Settle up first"):
        service.leave(group, jackson)  # Jackson owes money

    service.settle(group, jackson, PersonRef(name="Sam"))
    service.leave(group, jackson)  # fine once settled


def test_cannot_leave_as_the_only_sharer(service, group, people):
    jackson, *_ = people
    service.add_items(group, jackson, ["chips"], None, SplitRequest(everyone=False, include_me=True))

    with pytest.raises(GroceryError, match="only one sharing: chips"):
        service.leave(group, jackson)


def test_rejoining_after_leaving(service, group, people):
    jackson, *_ = people
    service.leave(group, jackson)
    service.add_items(group, service.people(group)[0], ["milk"], None, SplitRequest())

    result = service.join(group, 1001, "Jackson")

    assert result.person.id == jackson.id
    assert [item.name for item in result.added_to] == ["milk"]


def test_past_trips_still_name_people_who_left(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)
    service.settle(group, jackson, PersonRef(name="Sam"))
    service.leave(group, jackson)

    assert service.last_trip(group).people[jackson.id].display_name == "Jackson"


# --- Partial paybacks ---


@pytest.fixture
def jackson_owes_sam_10(service, group, people):
    jackson, sam, _ = people
    only_jackson = SplitRequest(everyone=False, include_me=True)
    service.add_items(group, jackson, ["steak"], 1000, only_jackson)
    service.record_payment(group, payer=sam)
    return jackson, sam


def test_payback_part_of_a_debt(service, group, jackson_owes_sam_10):
    jackson, sam = jackson_owes_sam_10

    result = service.payback(group, jackson, PersonRef(name="Sam"), 400)

    assert result.remaining.amount_cents == 600
    [balance] = service.balances(group).balances
    assert (balance.debtor_id, balance.creditor_id, balance.amount_cents) == (jackson.id, sam.id, 600)


def test_payback_of_the_exact_amount_settles(service, group, jackson_owes_sam_10):
    jackson, _ = jackson_owes_sam_10
    service.payback(group, jackson, PersonRef(name="Sam"), 400)

    result = service.payback(group, jackson, PersonRef(name="Sam"), 600)

    assert result.remaining is None
    assert service.balances(group).balances == ()
    with pytest.raises(GroceryError, match="already square"):
        service.settle(group, jackson, PersonRef(name="Sam"))


def test_payback_refuses_overpaying_and_wrong_direction(service, group, jackson_owes_sam_10):
    jackson, sam = jackson_owes_sam_10

    with pytest.raises(GroceryError, match=r"only owe Sam \$10.00"):
        service.payback(group, jackson, PersonRef(name="Sam"), 1001)
    with pytest.raises(GroceryError, match="don't owe Jackson anything"):
        service.payback(group, sam, PersonRef(name="Jackson"), 100)
    with pytest.raises(GroceryError, match="pay yourself"):
        service.payback(group, jackson, PersonRef(name="Jackson"), 100)


def test_settle_after_partial_payback_reports_the_rest(service, group, jackson_owes_sam_10):
    jackson, _ = jackson_owes_sam_10
    service.payback(group, jackson, PersonRef(name="Sam"), 400)

    result = service.settle(group, jackson, PersonRef(name="Sam"))

    assert result.balance.amount_cents == 600
    assert service.balances(group).balances == ()


def test_undo_refused_after_a_partial_payback(service, group, jackson_owes_sam_10):
    jackson, _ = jackson_owes_sam_10
    service.payback(group, jackson, PersonRef(name="Sam"), 400)

    with pytest.raises(GroceryError, match="already paid back part"):
        service.undo_last_payment(group)


def test_cannot_leave_with_a_partial_payback_outstanding(service, group, jackson_owes_sam_10):
    jackson, sam = jackson_owes_sam_10
    service.payback(group, jackson, PersonRef(name="Sam"), 400)

    with pytest.raises(GroceryError, match="Settle up first"):
        service.leave(group, sam)


# --- Stats and export ---


def test_stats_this_month_and_all_time(service, group, people, storage):
    from datetime import date

    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)
    storage._connection.execute("UPDATE trips SET created_at = '2026-11-15T10:00:00Z'")
    storage._connection.commit()
    service.add_items(group, jackson, ["eggs"], 300, SplitRequest())
    service.record_payment(group, payer=jackson)

    month = service.stats(group, this_month=True, today=date(2026, 12, 20))
    ever = service.stats(group, this_month=False, today=date(2026, 12, 20))

    assert (month.stats.trip_count, month.stats.total_cents) == (1, 300)
    assert month.since == date(2026, 12, 1)
    assert (ever.stats.trip_count, ever.stats.total_cents, ever.since) == (2, 1200, None)


def test_all_trip_reports_oldest_first(service, group, people):
    jackson, sam, _ = people
    service.add_items(group, jackson, ["milk"], 900, SplitRequest())
    service.record_payment(group, payer=sam)
    service.add_items(group, jackson, ["eggs"], 300, SplitRequest())
    service.record_payment(group, payer=jackson)

    reports = service.all_trip_reports(group)

    assert [report.trip.items[0].name for report in reports] == ["milk", "eggs"]


# --- Weekly reminders ---


def test_reminder_is_due_once_at_the_next_scheduled_time(service, group, people):
    from datetime import datetime, timedelta, timezone

    jackson, *_ = people
    service.add_items(group, jackson, ["milk"], None, SplitRequest())
    turned_on = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)  # a Sunday morning
    service.set_reminder(group, 777, "Sunday", 18, "UTC", now=turned_on)

    assert service.due_reminders(turned_on) == []  # never an instant catch-up
    six_pm = turned_on.replace(hour=18, minute=2)
    [due] = service.due_reminders(six_pm)
    assert (due.channel_id, [i.name for i in due.shopping.items]) == (777, ["milk"])

    service.mark_reminder_sent(group, six_pm)
    assert service.due_reminders(six_pm + timedelta(minutes=5)) == []
    assert len(service.due_reminders(six_pm + timedelta(days=7))) == 1


def test_reminder_settings_are_checked(service, group, people):
    from datetime import datetime, timezone

    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    with pytest.raises(GroceryError, match="day of the week"):
        service.set_reminder(group, 1, "funday", 18, "UTC", now)
    with pytest.raises(GroceryError, match="0 to 23"):
        service.set_reminder(group, 1, "sunday", 24, "UTC", now)
    with pytest.raises(GroceryError, match="isn't a timezone"):
        service.set_reminder(group, 1, "sunday", 18, "Nowhere/Land", now)
    with pytest.raises(GroceryError, match="already off"):
        service.stop_reminder(group)


def test_one_unreadable_reminder_does_not_block_the_others(service, storage, caplog):
    from datetime import datetime, timezone

    turned_on = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
    broken = service.group_for_server(1)
    working = service.group_for_server(2)
    # Saved directly, skipping the check: as if it came from a computer with other timezones.
    storage.set_reminder(broken, 1, 6, 18, "Atlantis/Lost_City", "2026-12-20T10:00:00Z")
    service.set_reminder(working, 2, "sunday", 18, "UTC", now=turned_on)

    due = service.due_reminders(turned_on.replace(hour=18, minute=1))
    assert [reminder.group_id for reminder in due] == [working]
    assert "Skipping unreadable reminder" in caplog.text
