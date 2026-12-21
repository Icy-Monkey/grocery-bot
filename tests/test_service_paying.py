"""Tests for paying: /paid, /trip and /undo-paid use cases (temporary database, no Discord)."""

import pytest

from core.errors import GroceryError
from services.grocery import SplitRequest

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
