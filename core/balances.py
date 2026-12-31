"""Netting debts into balances (spec section 4, rule 5).

If Sam owes Jackson $10 and Jackson owes Sam $4, the balance is: Sam owes
Jackson $6. Netting is per pair of people; version 1 doesn't route money
through third people.

Partial paybacks (v1.2): a payment from Jackson to Sam reduces what Jackson
owes Sam, so it's netted like a debt in the opposite direction.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from core.models import Debt, Payment


@dataclass(frozen=True)
class Balance:
    """After netting, one person owes another this much."""

    debtor_id: int
    creditor_id: int
    amount_cents: int


def net_balances(debts: Iterable[Debt], payments: Iterable[Payment] = ()) -> list[Balance]:
    """Net unsettled debts and paybacks into at most one balance per pair of people."""
    # Every amount as (who owes, who is owed, cents). A payback from A to B
    # means B now "owes" A that much back, which cancels part of A's debt.
    flows = [(d.debtor_id, d.creditor_id, d.amount_cents) for d in debts if not d.settled]
    flows += [(p.payee_id, p.payer_id, p.amount_cents) for p in payments if not p.settled]

    # For each pair (low id, high id): positive means low owes high.
    totals: dict[tuple[int, int], int] = {}
    for owes, owed, cents in flows:
        low, high = sorted((owes, owed))
        signed = cents if owes == low else -cents
        totals[(low, high)] = totals.get((low, high), 0) + signed

    balances = []
    for (low, high), amount in sorted(totals.items()):
        if amount > 0:
            balances.append(Balance(debtor_id=low, creditor_id=high, amount_cents=amount))
        elif amount < 0:
            balances.append(Balance(debtor_id=high, creditor_id=low, amount_cents=-amount))
    return balances


def balance_between(
    debts: Iterable[Debt], person_a: int, person_b: int, payments: Iterable[Payment] = ()
) -> Balance | None:
    """The net balance between two people, or None if they're even."""
    pair = {person_a, person_b}
    balances = net_balances(
        [debt for debt in debts if {debt.debtor_id, debt.creditor_id} == pair],
        [payment for payment in payments if {payment.payer_id, payment.payee_id} == pair],
    )
    return balances[0] if balances else None


@dataclass(frozen=True)
class PersonTotals:
    """One person's position after netting: what they owe and are owed in total."""

    owes_cents: int
    owed_cents: int


def totals_for(balances: Iterable[Balance], person_id: int) -> PersonTotals:
    """Add up everything one person owes and is owed across their balances."""
    owes = owed = 0
    for balance in balances:
        if balance.debtor_id == person_id:
            owes += balance.amount_cents
        elif balance.creditor_id == person_id:
            owed += balance.amount_cents
    return PersonTotals(owes_cents=owes, owed_cents=owed)


def outstanding_cents(debts: Iterable[Debt]) -> int:
    """How much of these debts hasn't been paid back yet."""
    return sum(debt.amount_cents for debt in debts if not debt.settled)


def next_to_pay(balances: Iterable[Balance]) -> tuple[int, int] | None:
    """Who should pay for the next trip: whoever owes the most overall (their id and how much).
    Paying evens things out. None if nobody owes anything."""
    net: dict[int, int] = {}
    for balance in balances:
        net[balance.debtor_id] = net.get(balance.debtor_id, 0) + balance.amount_cents
        net[balance.creditor_id] = net.get(balance.creditor_id, 0) - balance.amount_cents
    owing = [(cents, person_id) for person_id, cents in net.items() if cents > 0]
    if not owing:
        return None
    cents, person_id = max(owing, key=lambda pair: (pair[0], -pair[1]))  # ties: whoever joined first
    return person_id, cents
