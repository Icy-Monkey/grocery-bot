"""The grocery service: every use case the bot offers, independent of Discord."""

import logging
from collections.abc import Callable, Sequence
from datetime import date, datetime, timezone
from dataclasses import dataclass, field, replace

from core.balances import Balance, balance_between, net_balances
from core.errors import GroceryError
from core.items import clean_item_name, find_item, priced_total, unpriced
from core.money import format_cents
from core.models import Item, Person, SplitType, Trip
from core.reminders import DAYS, Reminder, is_due, parse_timezone
from core.splitting import TripBreakdown, calculate_trip
from core.stats import SpendingStats, spending_stats
from storage.store import NewItem, Storage

MAX_PERSON_NAME_LENGTH = 32
MAX_ITEMS_PER_ADD = 20
# Words the split and person options treat specially (see bot/parsing.py).
RESERVED_NAMES = {"me", "everyone", "all", "you"}


# --- Inputs: how a chat adapter describes what the user typed ---


log = logging.getLogger(__name__)

@dataclass(frozen=True)
class PersonRef:
    """A person as the user named them: by chat account, or by name."""

    discord_user_id: int | None = None
    name: str | None = None

    def __str__(self) -> str:
        return self.name if self.name is not None else "That person"


@dataclass(frozen=True)
class SplitRequest:
    """Who should share an item, as the user asked for it."""

    everyone: bool = True
    include_me: bool = False
    people: tuple[PersonRef, ...] = ()


# --- Results: what the service hands back for the adapter to display ---


@dataclass(frozen=True)
class JoinResult:
    person: Person
    group_size: int
    added_to: tuple[Item, ...]  # open "everyone" items the new person now shares


@dataclass(frozen=True)
class LeaveResult:
    person: Person
    removed_from: tuple[Item, ...]  # open items they no longer share


@dataclass(frozen=True)
class ShoppingList:
    items: tuple[Item, ...]
    people: dict[int, Person]  # everyone in the group, by id, in join order
    last_prices: dict[str, int] = field(default_factory=dict)  # lowercase name -> cents

    def last_price(self, item: Item) -> int | None:
        """What this item cost last time it was bought, if ever."""
        return self.last_prices.get(item.name.lower())

    @property
    def total_cents(self) -> int:
        return priced_total(self.items)

    @property
    def unpriced(self) -> list[Item]:
        return unpriced(self.items)


@dataclass(frozen=True)
class TripReport:
    trip: Trip
    breakdown: TripBreakdown
    people: dict[int, Person]


@dataclass(frozen=True)
class BalanceReport:
    balances: tuple[Balance, ...]
    people: dict[int, Person]


@dataclass(frozen=True)
class SettleResult:
    other: Person
    balance: Balance | None  # the net amount before settling; None if they were even
    debts_settled: int


@dataclass(frozen=True)
class HistoryReport:
    trips: tuple[Trip, ...]  # newest first
    people: dict[int, Person]


@dataclass(frozen=True)
class PaybackResult:
    other: Person  # who was paid back
    amount_cents: int
    remaining: Balance | None  # what's still owed between the two; None if square now


@dataclass(frozen=True)
class StatsReport:
    stats: SpendingStats
    people: dict[int, Person]
    since: date | None  # None means all time


@dataclass(frozen=True)
class DueReminder:
    """A weekly check-in to post now, with what it should say."""

    group_id: int
    channel_id: int
    shopping: ShoppingList
    balances: BalanceReport


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GroceryService:
    """Every use case, as plain method calls. Raises GroceryError for user mistakes."""

    def __init__(self, storage: Storage, item_check: Callable[[int, list[str]], None] | None = None) -> None:
        """item_check(group_id, names) raises GroceryError for items that can't be added, like ones the
        group's store doesn't sell (services/store.py's require_sold). None: any name is fine."""
        self._storage = storage
        self._item_check = item_check

    def _check_items(self, group_id: int, names: list[str]) -> None:
        if self._item_check is not None:
            self._item_check(group_id, names)

    # --- Groups and people ---

    def group_for_server(self, server_id: int) -> int:
        return self._storage.get_or_create_group(server_id)

    def people(self, group_id: int) -> list[Person]:
        return self._storage.list_people(group_id)

    def require_member(
        self, group_id: int, discord_user_id: int, current_name: str | None = None
    ) -> Person:
        """The person running a command. They must have joined first.

        If their chat name changed since they joined, the saved name is updated.
        """
        person = self._storage.find_person_by_discord_id(group_id, discord_user_id)
        if person is None:
            if self._storage.find_person_by_discord_id(group_id, discord_user_id, include_left=True):
                raise GroceryError("You left the group. Use /join to come back.")
            raise GroceryError("You're not in the group yet. Use /join first.")
        if current_name and current_name != person.display_name:
            self._storage.rename_person(person.id, current_name)
            person = replace(person, display_name=current_name)
        return person

    def join(self, group_id: int, discord_user_id: int, display_name: str) -> JoinResult:
        existing = self._storage.find_person_by_discord_id(group_id, discord_user_id, include_left=True)
        if existing and not existing.has_left:
            raise GroceryError("You're already in the group.")
        if existing:  # they left before: bring back the same person
            person = self._storage.rejoin(existing.id, display_name)
        else:
            person = self._storage.add_person(group_id, display_name, discord_user_id)
        return self._finish_join(group_id, person)

    def leave(self, group_id: int, actor: Person) -> LeaveResult:
        """Leave the group: only once settled up, and not while sole sharer of an item."""
        involved = [(d.debtor_id, d.creditor_id) for d in self._storage.unsettled_debts(group_id)]
        involved += [(p.payer_id, p.payee_id) for p in self._storage.unsettled_payments(group_id)]
        if any(actor.id in pair for pair in involved):
            raise GroceryError(
                "You still owe or are owed money. Settle up first: /balance shows who, "
                "and /settle clears it once you've paid each other back."
            )
        shared = [item for item in self._storage.open_items(group_id) if actor.id in item.split_among]
        only_mine = [item for item in shared if item.split_among == (actor.id,)]
        if only_mine:
            listed = ", ".join(item.name for item in only_mine)
            raise GroceryError(
                f"You're the only one sharing: {listed}. Take those off the list with /remove, "
                "or give them to someone else with /split, then try again."
            )
        for item in shared:
            self._storage.remove_from_split(item.id, actor.id)
        self._storage.mark_left(actor.id)
        return LeaveResult(person=actor, removed_from=tuple(shared))

    def join_as(self, group_id: int, name: str) -> JoinResult:
        """Add a pretend roommate (test mode only; the adapter decides if it's allowed)."""
        name = " ".join(name.split())
        if not name or len(name) > MAX_PERSON_NAME_LENGTH:
            raise GroceryError(f"Names need 1 to {MAX_PERSON_NAME_LENGTH} characters.")
        if name.casefold() in RESERVED_NAMES:
            raise GroceryError(f"'{name}' has a special meaning in commands. Pick another name.")
        if "," in name or name.startswith(("@", "#", "<")):
            raise GroceryError(
                "Names can't contain commas or start with @, # or <, because those "
                "have special meanings in commands. Pick another name."
            )
        if self._storage.find_person_by_name(group_id, name):
            raise GroceryError(f"Someone named {name} is already in the group. Try another name.")
        person = self._storage.add_person(group_id, name)
        return self._finish_join(group_id, person)

    def _finish_join(self, group_id: int, person: Person) -> JoinResult:
        added_to = self._storage.add_to_everyone_items(group_id, person.id)
        size = len(self._storage.list_people(group_id))
        return JoinResult(person=person, group_size=size, added_to=tuple(added_to))

    def resolve_person(self, group_id: int, ref: PersonRef) -> Person:
        """Find the group member someone named, or explain why we can't."""
        if ref.discord_user_id is not None:
            person = self._storage.find_person_by_discord_id(group_id, ref.discord_user_id)
            if person is None:
                raise GroceryError(f"{ref} isn't in the group yet. They can join with /join.")
            return person

        people = self._storage.list_people(group_id)
        wanted = (ref.name or "").casefold()
        matches = [person for person in people if person.display_name.casefold() == wanted]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise GroceryError(f"More than one person is called {ref.name}. Use an @mention instead.")
        everyone = ", ".join(person.display_name for person in people)
        raise GroceryError(f"I don't know anyone called '{ref.name}'. People in the group: {everyone}.")

    # --- The list ---

    def shopping_list(self, group_id: int) -> ShoppingList:
        people = {person.id: person for person in self._storage.list_people(group_id)}
        return ShoppingList(
            items=tuple(self._storage.open_items(group_id)),
            people=people,
            last_prices=self._storage.last_prices(group_id),
        )

    def add_items(
        self,
        group_id: int,
        actor: Person,
        names: Sequence[str],
        price_cents: int | None,
        split: SplitRequest,
    ) -> list[Item]:
        """Add one or more items, all split the same way."""
        cleaned = [clean_item_name(name) for name in names if name.strip()]
        if not cleaned:
            raise GroceryError("Tell me what to add, like /add milk.")
        if len(cleaned) > MAX_ITEMS_PER_ADD:
            raise GroceryError(f"That's a lot! Add at most {MAX_ITEMS_PER_ADD} items at a time.")
        if price_cents is not None and len(cleaned) > 1:
            raise GroceryError(
                "A price only works when adding one item. Add them one at a time, "
                "or set prices later with /price."
            )
        split_type, members = self._resolve_split(group_id, actor, split)
        self._check_items(group_id, cleaned)
        return self._storage.add_items(group_id, cleaned, price_cents, split_type, actor.id, members)

    def remove_item(self, group_id: int, actor: Person, query: str) -> Item:
        item = self._find_open_item(group_id, actor, query)
        self._storage.remove_item(item.id)
        return item

    def set_price(self, group_id: int, actor: Person, query: str, price_cents: int) -> Item:
        item = self._find_open_item(group_id, actor, query)
        self._storage.set_item_price(item.id, price_cents)
        return self._storage.get_item(item.id)

    def set_price_to_last(self, group_id: int, actor: Person, query: str) -> Item:
        """Set an item's price to what it cost last time."""
        item = self._find_open_item(group_id, actor, query)
        last = self._storage.last_prices(group_id).get(item.name.lower())
        if last is None:
            raise GroceryError(f"I don't know what {item.name} cost before. Give a price, like 3.99.")
        self._storage.set_item_price(item.id, last)
        return self._storage.get_item(item.id)

    def rename_item(self, group_id: int, item_id: int, new_name: str) -> Item:
        """Give an open item a more exact name ('milk' -> 'Lactaid 2% milk')."""
        item = self._open_item_by_id(group_id, item_id)
        name = clean_item_name(new_name)
        if name.casefold() != item.name.casefold():
            self._check_items(group_id, [name])
        self._storage.rename_item(item.id, name)
        return self._storage.get_item(item.id)

    def find_open_item(self, group_id: int, actor: Person, query: str) -> Item:
        """An item on the list by name or number, like the slash commands find it."""
        return self._find_open_item(group_id, actor, query)

    def open_item(self, group_id: int, item_id: int) -> Item:
        """An item that's still on the list, by id (it may have been removed or paid for)."""
        return self._open_item_by_id(group_id, item_id)

    def set_price_by_id(self, group_id: int, item_id: int, price_cents: int) -> Item:
        item = self._open_item_by_id(group_id, item_id)
        self._storage.set_item_price(item.id, price_cents)
        return self._storage.get_item(item.id)

    def change_split_by_id(self, group_id: int, actor: Person, item_id: int, split: SplitRequest) -> Item:
        item = self._open_item_by_id(group_id, item_id)
        split_type, members = self._resolve_split(group_id, actor, split)
        self._storage.set_item_split(item.id, split_type, members)
        return self._storage.get_item(item.id)

    def _open_item_by_id(self, group_id: int, item_id: int) -> Item:
        for item in self._storage.open_items(group_id):
            if item.id == item_id:
                return item
        raise GroceryError("That item isn't on the list anymore (it was removed or paid for).")

    def repeat_last_trip(self, group_id: int, actor: Person) -> list[Item]:
        """Put everything from the last trip back on the list, split the same way, unpriced.

        People who have since left are dropped from splits; "everyone" items go
        to whoever is in the group now.
        """
        trip = self._storage.last_trip(group_id)
        if trip is None:
            raise GroceryError("No trips yet, so there's nothing to repeat.")
        current = [person.id for person in self._storage.list_people(group_id)]
        new_items = []
        for item in trip.items:
            adder = item.added_by if item.added_by in current else actor.id
            if item.split_type is SplitType.EVERYONE:
                members = current
            elif item.split_type is SplitType.ME:
                members = [adder]
            else:
                members = [person for person in item.split_among if person in current] or [actor.id]
            new_items.append(NewItem(item.name, None, item.split_type, adder, tuple(members)))
        return self._storage.add_item_batch(group_id, new_items)

    def exclude(self, group_id: int, actor: Person, query: str, ref: PersonRef) -> tuple[Item, Person]:
        """Leave someone out of an item's split."""
        item = self._find_open_item(group_id, actor, query)
        person = self.resolve_person(group_id, ref)
        if person.id not in item.split_among:
            raise GroceryError(f"{person.display_name} isn't part of the {item.name} split.")
        if item.split_among == (person.id,):
            raise GroceryError(
                f"{person.display_name} is the only one sharing {item.name}, so it would have "
                f"nobody to split it. Use /remove {item.name} to take it off the list instead."
            )
        self._storage.remove_from_split(item.id, person.id)
        return self._storage.get_item(item.id), person

    def change_split(self, group_id: int, actor: Person, query: str, split: SplitRequest) -> Item:
        """Replace who shares an item."""
        item = self._find_open_item(group_id, actor, query)
        split_type, members = self._resolve_split(group_id, actor, split)
        self._storage.set_item_split(item.id, split_type, members)
        return self._storage.get_item(item.id)

    # --- Paying ---

    def record_payment(self, group_id: int, payer: Person) -> TripReport:
        """Someone bought everything on the list: create the trip and its debts."""
        items = self._storage.open_items(group_id)
        breakdown = calculate_trip(items, payer.id)  # refuses unpriced items or an empty list
        trip = self._storage.create_trip(
            group_id, payer.id, breakdown.total_cents, [item.id for item in items], breakdown.debts
        )
        return self._report(group_id, trip)

    def last_trip(self, group_id: int) -> TripReport:
        trip = self._storage.last_trip(group_id)
        if trip is None:
            raise GroceryError("No trips yet. After buying the groceries, run /paid.")
        return self._report(group_id, trip)

    def undo_last_payment(self, group_id: int) -> TripReport:
        """Undo the latest /paid, as long as none of its debts were paid back."""
        report = self.last_trip(group_id)
        if any(debt.settled for debt in report.trip.debts):
            raise GroceryError(
                "Some of the last trip's debts were already settled, so it can't be undone."
            )
        trip_pairs = {frozenset((debt.debtor_id, debt.creditor_id)) for debt in report.trip.debts}
        if any(frozenset((p.payer_id, p.payee_id)) in trip_pairs
               for p in self._storage.unsettled_payments(group_id)):
            raise GroceryError(
                "Someone has already paid back part of what they owe for the last trip, "
                "so it can't be undone safely."
            )
        self._storage.delete_trip(report.trip.id)
        return report

    def _report(self, group_id: int, trip: Trip) -> TripReport:
        """A trip plus its breakdown, recalculated from the saved items and splits.

        Bought items can't be changed any more, so this always matches the
        debts saved when the trip was created.
        """
        people = {person.id: person for person in self._storage.list_people(group_id, include_left=True)}
        return TripReport(trip=trip, breakdown=calculate_trip(trip.items, trip.paid_by), people=people)

    def history(self, group_id: int, limit: int = 10) -> HistoryReport:
        """The latest trips, newest first."""
        trips = self._storage.recent_trips(group_id, limit)
        if not trips:
            raise GroceryError("No trips yet. After buying the groceries, run /paid.")
        people = {person.id: person for person in self._storage.list_people(group_id, include_left=True)}
        return HistoryReport(trips=tuple(trips), people=people)

    def stats(self, group_id: int, this_month: bool = True, today: date | None = None) -> StatsReport:
        """Spending statistics for this calendar month (UTC) or all time."""
        today = today or datetime.now(timezone.utc).date()
        since = today.replace(day=1) if this_month else None
        trips = self._storage.trips_since(group_id, since.isoformat() if since else None)
        people = {person.id: person for person in self._storage.list_people(group_id, include_left=True)}
        return StatsReport(stats=spending_stats(trips), people=people, since=since)

    def all_trip_reports(self, group_id: int) -> list[TripReport]:
        """Every trip with its breakdown, oldest first (for exporting)."""
        return [self._report(group_id, trip) for trip in self._storage.trips_since(group_id)]

    # --- Balances ---

    def balances(self, group_id: int) -> BalanceReport:
        """Who owes whom across all unsettled trips, netted per pair."""
        balances = net_balances(
            self._storage.unsettled_debts(group_id), self._storage.unsettled_payments(group_id)
        )
        people = {person.id: person for person in self._storage.list_people(group_id, include_left=True)}
        return BalanceReport(balances=tuple(balances), people=people)

    def settle(self, group_id: int, actor: Person, ref: PersonRef) -> SettleResult:
        """Mark everything between the actor and someone else as paid back."""
        other = self.resolve_person(group_id, ref)
        if other.id == actor.id:
            raise GroceryError("You can't settle up with yourself. Name the person you paid or who paid you.")
        balance = self._balance_between(group_id, actor.id, other.id)
        settled = self._storage.settle_debts_between(group_id, actor.id, other.id)
        if settled == 0:
            raise GroceryError(f"You and {other.display_name} are already square. Nothing to settle.")
        return SettleResult(other=other, balance=balance, debts_settled=settled)

    def payback(self, group_id: int, actor: Person, ref: PersonRef, amount_cents: int) -> PaybackResult:
        """Record that the actor paid someone back part (or all) of what they owe them."""
        other = self.resolve_person(group_id, ref)
        if other.id == actor.id:
            raise GroceryError("You can't pay yourself back. Name the person you paid.")
        owed = self._balance_between(group_id, actor.id, other.id)
        if owed is None or owed.debtor_id != actor.id:
            raise GroceryError(
                f"You don't owe {other.display_name} anything right now. "
                "If they paid you, they can run /payback."
            )
        if amount_cents > owed.amount_cents:
            raise GroceryError(
                f"You only owe {other.display_name} {format_cents(owed.amount_cents)}. "
                f"If you paid it all, use /settle {other.display_name}."
            )
        self._storage.add_payment(group_id, actor.id, other.id, amount_cents)
        remaining = self._balance_between(group_id, actor.id, other.id)
        if remaining is None:  # paid exactly what was owed: tidy up as a settle
            self._storage.settle_debts_between(group_id, actor.id, other.id)
        return PaybackResult(other=other, amount_cents=amount_cents, remaining=remaining)

    def _balance_between(self, group_id: int, person_a: int, person_b: int) -> Balance | None:
        return balance_between(
            self._storage.unsettled_debts(group_id),
            person_a,
            person_b,
            self._storage.unsettled_payments(group_id),
        )

    # --- Weekly reminders ---

    def set_reminder(
        self, group_id: int, channel_id: int, day: str, hour: int, timezone_name: str, now: datetime
    ) -> Reminder:
        """Turn on (or change) the weekly check-in. The first post is at the next scheduled time."""
        day_key = day.strip().lower()
        if day_key not in DAYS:
            raise GroceryError(f"'{day}' isn't a day of the week. Try sunday.")
        if not 0 <= hour <= 23:
            raise GroceryError("The hour must be 0 to 23 (24-hour clock, e.g. 18 for 6pm).")
        tz = parse_timezone(timezone_name.strip())
        # Counting "now" as the last post means turning it on never posts a catch-up right away.
        self._storage.set_reminder(group_id, channel_id, DAYS.index(day_key), hour, tz, _utc_text(now))
        return self._storage.get_reminder(group_id)

    def stop_reminder(self, group_id: int) -> None:
        if not self._storage.delete_reminder(group_id):
            raise GroceryError("Weekly reminders are already off.")

    def reminder(self, group_id: int) -> Reminder | None:
        return self._storage.get_reminder(group_id)

    def due_reminders(self, now: datetime) -> list[DueReminder]:
        """Every group whose weekly check-in should be posted now.

        A setting that can't be read (say, a timezone this computer doesn't know)
        is skipped with a warning, so it never blocks other servers' check-ins.
        """
        due = []
        for reminder in self._storage.all_reminders():
            try:
                if not is_due(reminder.schedule, now, reminder.last_sent):
                    continue
            except (KeyError, ValueError):  # ZoneInfoNotFoundError is a KeyError
                log.warning("Skipping unreadable reminder for group %s: %s", reminder.group_id, reminder.schedule)
                continue
            due.append(
                DueReminder(
                    group_id=reminder.group_id,
                    channel_id=reminder.channel_id,
                    shopping=self.shopping_list(reminder.group_id),
                    balances=self.balances(reminder.group_id),
                )
            )
        return due

    def mark_reminder_sent(self, group_id: int, now: datetime) -> None:
        self._storage.mark_reminder_sent(group_id, _utc_text(now))

    # --- Helpers ---

    def _find_open_item(self, group_id: int, actor: Person, query: str) -> Item:
        names = {person.id: person.display_name for person in self._storage.list_people(group_id)}
        return find_item(self._storage.open_items(group_id), query, actor.id, names)

    def _resolve_split(
        self, group_id: int, actor: Person, split: SplitRequest
    ) -> tuple[SplitType, list[int]]:
        """Turn a split request into a split type and member ids in join order."""
        if split.everyone:
            return SplitType.EVERYONE, [person.id for person in self._storage.list_people(group_id)]
        member_ids = {self.resolve_person(group_id, ref).id for ref in split.people}
        if split.include_me:
            member_ids.add(actor.id)
        if not member_ids:
            raise GroceryError("Say who shares it: me, everyone, or some names.")
        split_type = SplitType.ME if member_ids == {actor.id} else SplitType.PEOPLE
        return split_type, sorted(member_ids)  # person ids are in join order
