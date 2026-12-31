"""Randomized simulation: many random months of roommate life, checked step by step.

Each run does random joins, items, prices, splits, /paid, /payback, /settle
and /undo-paid through the real service and a temporary database. Alongside,
it keeps its own simple ledger of each person's position:

    position = paid at the store - their shares + paid back to others - paid back to them

(a settle counts as the debtor paying the creditor the net amount).

After every step, the bot's balances must match that ledger exactly:
what each person is owed minus what they owe equals their position. This
catches bugs in netting, settling, paybacks and undo that no single
hand-written example would.
"""

import random

import pytest

from core.balances import totals_for
from core.errors import GroceryError
from services.grocery import GroceryService, PersonRef, SplitRequest

SERVER_ID = 42
STEPS = 120


class Simulation:
    def __init__(self, service: GroceryService, seed: int) -> None:
        self.service = service
        self.rng = random.Random(seed)
        self.group = service.group_for_server(SERVER_ID)
        self.people = [service.join(self.group, 1, "P0").person]
        self.position: dict[int, int] = {self.people[0].id: 0}
        self.trips = []  # reports of trips still in place, newest last

    # --- Random actions ---

    def join(self) -> None:
        person = self.service.join_as(self.group, f"P{len(self.position)}").person
        self.people.append(person)
        self.position[person.id] = 0

    def add(self) -> None:
        actor = self.rng.choice(self.people)
        others = [p for p in self.people if p.id != actor.id]
        kind = self.rng.choice(["everyone", "me", "people"])
        if kind == "everyone" or not others:
            split = SplitRequest()
        elif kind == "me":
            split = SplitRequest(everyone=False, include_me=True)
        else:
            chosen = self.rng.sample(others, self.rng.randint(1, len(others)))
            split = SplitRequest(
                everyone=False,
                include_me=self.rng.random() < 0.5,
                people=tuple(PersonRef(name=p.display_name) for p in chosen),
            )
        price = self.rng.choice([1, 2, 99, 100, 333, 1000, 1001, 2599, self.rng.randint(1, 9999)])
        self.service.add_items(self.group, actor, [f"item{self.rng.randint(1, 5)}"], price, split)

    def pay(self) -> None:
        if not self.service.shopping_list(self.group).items:
            return
        payer = self.rng.choice(self.people)
        report = self.service.record_payment(self.group, payer)
        assert sum(report.breakdown.shares.values()) == report.trip.total_cents
        self._apply_trip(report, sign=1)
        self.trips.append(report)

    def undo(self) -> None:
        try:
            report = self.service.undo_last_payment(self.group)
        except GroceryError:
            return  # refused (settled or paid back): the ledger is unchanged
        assert self.trips and report.trip.id == self.trips[-1].trip.id
        self._apply_trip(self.trips.pop(), sign=-1)
        # The items are back on the list; clear them so later trips stay simple.
        for item in self.service.shopping_list(self.group).items:
            self.service.remove_item(self.group, self.people[0], f"#{item.id}")

    def payback(self) -> None:
        balances = self.service.balances(self.group).balances
        if not balances:
            return
        balance = self.rng.choice(balances)
        debtor = self._person(balance.debtor_id)
        creditor = self._person(balance.creditor_id)
        amount = self.rng.randint(1, balance.amount_cents)
        self.service.payback(self.group, debtor, PersonRef(name=creditor.display_name), amount)
        self.position[debtor.id] += amount
        self.position[creditor.id] -= amount

    def settle(self) -> None:
        balances = self.service.balances(self.group).balances
        if not balances:
            return
        balance = self.rng.choice(balances)
        actor = self._person(self.rng.choice([balance.debtor_id, balance.creditor_id]))
        other_id = balance.creditor_id if actor.id == balance.debtor_id else balance.debtor_id
        result = self.service.settle(self.group, actor, PersonRef(name=self._person(other_id).display_name))
        assert result.balance == balance
        self.position[balance.debtor_id] += balance.amount_cents
        self.position[balance.creditor_id] -= balance.amount_cents

    # --- Checking ---

    def check(self) -> None:
        report = self.service.balances(self.group)
        pairs = [frozenset((b.debtor_id, b.creditor_id)) for b in report.balances]
        assert len(pairs) == len(set(pairs)), "at most one balance per pair"
        assert all(b.amount_cents > 0 for b in report.balances)
        for person_id, position in self.position.items():
            totals = totals_for(report.balances, person_id)
            assert totals.owed_cents - totals.owes_cents == position, f"person {person_id}"
        assert sum(self.position.values()) == 0, "money is never created or lost"

    def _apply_trip(self, report, sign: int) -> None:
        self.position[report.trip.paid_by] += sign * report.trip.total_cents
        for person_id, cents in report.breakdown.shares.items():
            self.position[person_id] -= sign * cents

    def _person(self, person_id: int):
        return next(p for p in self.people if p.id == person_id)


@pytest.mark.parametrize("seed", range(30))
def test_random_months_keep_balances_consistent(service, seed):
    sim = Simulation(service, seed)
    actions = [sim.join] * 1 + [sim.add] * 8 + [sim.pay] * 3 + [sim.payback] * 2 + [sim.settle] * 1 + [sim.undo] * 1
    for _ in range(STEPS):
        if len(sim.people) < 6 and sim.rng.random() < 0.08:
            sim.join()
        else:
            sim.rng.choice(actions)()
        sim.check()
