"""Tests for the list use cases in services/grocery.py (temporary database, no Discord)."""

import pytest

from core.errors import GroceryError
from core.models import SplitType
from services.grocery import PersonRef, SplitRequest

SERVER_ID = 111222333444555666
JACKSON_ACCOUNT = 1001
SAM_ACCOUNT = 1002

ME_ONLY = SplitRequest(everyone=False, include_me=True)


@pytest.fixture
def group(service):
    return service.group_for_server(SERVER_ID)


@pytest.fixture
def jackson(service, group):
    return service.join(group, JACKSON_ACCOUNT, "Jackson").person


@pytest.fixture
def sam(service, group, jackson):
    return service.join(group, SAM_ACCOUNT, "Sam").person


# --- Joining ---


def test_must_join_before_using_commands(service, group):
    with pytest.raises(GroceryError, match="/join first"):
        service.require_member(group, JACKSON_ACCOUNT)


def test_joining_twice_is_refused(service, group, jackson):
    with pytest.raises(GroceryError, match="already in the group"):
        service.join(group, JACKSON_ACCOUNT, "Jackson")


def test_join_as_rejects_special_and_taken_names(service, group, jackson):
    for bad in ["me", "Everyone", "all", "jackson", "", "x" * 33, "@everyone", "Sam, Jr", "#7", "<@1>"]:
        with pytest.raises(GroceryError):
            service.join_as(group, bad)


def test_late_joiner_is_added_to_everyone_items_and_told_which(service, group, jackson, sam):
    milk, = service.add_items(group, jackson, ["milk"], None, SplitRequest())
    service.add_items(group, jackson, ["chips"], None, ME_ONLY)

    result = service.join_as(group, "Alex")

    assert [item.name for item in result.added_to] == ["milk"]
    assert result.group_size == 3
    assert result.person.id in service.shopping_list(group).items[0].split_among


# --- Adding ---


def test_add_defaults_to_everyone(service, group, jackson, sam):
    milk, = service.add_items(group, jackson, ["milk"], 399, SplitRequest())

    assert milk.split_type is SplitType.EVERYONE
    assert milk.split_among == (jackson.id, sam.id)


def test_add_several_items_at_once(service, group, jackson):
    items = service.add_items(group, jackson, ["milk", " eggs ", "", "bread"], None, SplitRequest())

    assert [item.name for item in items] == ["milk", "eggs", "bread"]


def test_price_only_allowed_with_one_item(service, group, jackson):
    with pytest.raises(GroceryError, match="one item"):
        service.add_items(group, jackson, ["milk", "eggs"], 399, SplitRequest())


def test_add_split_me(service, group, jackson, sam):
    chips, = service.add_items(group, jackson, ["chips"], None, ME_ONLY)

    assert chips.split_type is SplitType.ME
    assert chips.split_among == (jackson.id,)


def test_add_split_named_people_by_mention_and_name(service, group, jackson, sam):
    alex = service.join_as(group, "Alex").person
    split = SplitRequest(
        everyone=False,
        people=(PersonRef(discord_user_id=SAM_ACCOUNT, name="<@1002>"), PersonRef(name="alex")),
    )

    pizza, = service.add_items(group, jackson, ["pizza"], None, split)

    assert pizza.split_type is SplitType.PEOPLE
    assert pizza.split_among == (sam.id, alex.id)  # not Jackson: he didn't say "me"


def test_unknown_name_lists_the_group(service, group, jackson, sam):
    split = SplitRequest(everyone=False, people=(PersonRef(name="Alx"),))

    with pytest.raises(GroceryError, match="anyone called 'Alx'. People in the group: Jackson, Sam"):
        service.add_items(group, jackson, ["pizza"], None, split)


# --- Changing the list ---


def test_set_price_and_remove(service, group, jackson):
    service.add_items(group, jackson, ["milk"], None, SplitRequest())

    assert service.set_price(group, jackson, "milk", 399).price_cents == 399
    assert service.remove_item(group, jackson, "milk").name == "milk"
    assert service.shopping_list(group).items == ()


def test_duplicate_names_resolve_to_your_own(service, group, jackson, sam):
    service.add_items(group, jackson, ["chips"], None, ME_ONLY)
    sams_chips, = service.add_items(group, sam, ["chips"], None, ME_ONLY)

    assert service.set_price(group, sam, "chips", 299).id == sams_chips.id


def test_exclude_someone(service, group, jackson, sam):
    service.add_items(group, jackson, ["milk"], None, SplitRequest())

    milk, person = service.exclude(group, jackson, "milk", PersonRef(name="Sam"))

    assert milk.split_among == (jackson.id,)
    assert person == sam


def test_exclude_refuses_to_leave_an_item_with_nobody(service, group, jackson, sam):
    service.add_items(group, jackson, ["chips"], None, ME_ONLY)

    with pytest.raises(GroceryError, match="nobody to split"):
        service.exclude(group, jackson, "chips", PersonRef(name="Jackson"))
    with pytest.raises(GroceryError, match="isn't part of"):
        service.exclude(group, jackson, "chips", PersonRef(name="Sam"))


def test_change_split(service, group, jackson, sam):
    service.add_items(group, jackson, ["chips"], None, ME_ONLY)

    chips = service.change_split(group, jackson, "chips", SplitRequest())

    assert chips.split_type is SplitType.EVERYONE
    assert chips.split_among == (jackson.id, sam.id)


def test_shopping_list_totals(service, group, jackson):
    service.add_items(group, jackson, ["milk"], 399, SplitRequest())
    service.add_items(group, jackson, ["eggs"], None, SplitRequest())

    shopping = service.shopping_list(group)

    assert shopping.total_cents == 399
    assert [item.name for item in shopping.unpriced] == ["eggs"]


def test_nickname_changes_are_picked_up(service, group, jackson):
    person = service.require_member(group, JACKSON_ACCOUNT, current_name="Jacks")

    assert person.display_name == "Jacks"
    assert [p.display_name for p in service.people(group)] == ["Jacks"]


# --- Price memory and repeating trips ---


def _buy_everything(service, group, payer):
    return service.record_payment(group, payer)


def test_last_price_hint_and_price_last(service, group, jackson, sam):
    service.add_items(group, jackson, ["milk"], 399, SplitRequest())
    _buy_everything(service, group, jackson)
    service.add_items(group, jackson, ["Milk"], None, SplitRequest())

    shopping = service.shopping_list(group)
    assert shopping.last_price(shopping.items[0]) == 399

    assert service.set_price_to_last(group, jackson, "milk").price_cents == 399


def test_price_last_without_history(service, group, jackson):
    service.add_items(group, jackson, ["saffron"], None, SplitRequest())

    with pytest.raises(GroceryError, match="don't know what saffron cost"):
        service.set_price_to_last(group, jackson, "saffron")


def test_repeat_last_trip_keeps_splits_and_drops_prices(service, group, jackson, sam):
    service.add_items(group, jackson, ["milk"], 399, SplitRequest())
    service.add_items(group, sam, ["chips"], 250, ME_ONLY)
    _buy_everything(service, group, jackson)
    alex = service.join_as(group, "Alex").person

    repeated = service.repeat_last_trip(group, jackson)

    milk, chips = repeated
    assert (milk.name, milk.price_cents, milk.split_among) == ("milk", None, (jackson.id, sam.id, alex.id))
    assert (chips.name, chips.added_by, chips.split_among) == ("chips", sam.id, (sam.id,))


def test_repeat_drops_people_who_left(service, group, jackson, sam):
    split = SplitRequest(everyone=False, include_me=True, people=(PersonRef(name="Sam"),))
    service.add_items(group, jackson, ["pizza"], 1000, split)
    _buy_everything(service, group, jackson)
    service.settle(group, jackson, PersonRef(name="Sam"))
    service.leave(group, sam)

    [pizza] = service.repeat_last_trip(group, jackson)

    assert pizza.split_among == (jackson.id,)


def test_repeat_with_no_trips(service, group, jackson):
    with pytest.raises(GroceryError, match="nothing to repeat"):
        service.repeat_last_trip(group, jackson)


def test_people_who_left_are_told_how_to_come_back(service, group):
    service.join(group, 5005, "Robin")
    robin = service.require_member(group, 5005)
    service.leave(group, robin)

    with pytest.raises(GroceryError, match="You left the group. Use /join to come back."):
        service.require_member(group, 5005)
    with pytest.raises(GroceryError, match="not in the group yet"):
        service.require_member(group, 6006)
