"""Netting debts into balances (spec section 4, rule 5).

If Sam owes Jackson $10 and Jackson owes Sam $4, the balance is: Sam owes
Jackson $6. Netting is per pair of people; version 1 doesn't route money
through third people.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from core.models import Debt


@dataclass(frozen=True)
class Balance:
    """After netting, one person owes another this much."""

    debtor_id: int
    creditor_id: int
    amount_cents: int


def net_balances(debts: Iterable[Debt]) -> list[Balance]:
    """Net every unsettled debt into at most one balance per pair of people."""
    # For each pair (low id, high id): positive means low owes high.
    totals: dict[tuple[int, int], int] = {}
    for debt in debts:
        if debt.settled:
            continue
        low, high = sorted((debt.debtor_id, debt.creditor_id))
        signed = debt.amount_cents if debt.debtor_id == low else -debt.amount_cents
        totals[(low, high)] = totals.get((low, high), 0) + signed

    balances = []
    for (low, high), amount in sorted(totals.items()):
        if amount > 0:
            balances.append(Balance(debtor_id=low, creditor_id=high, amount_cents=amount))
        elif amount < 0:
            balances.append(Balance(debtor_id=high, creditor_id=low, amount_cents=-amount))
    return balances


def balance_between(debts: Iterable[Debt], person_a: int, person_b: int) -> Balance | None:
    """The net balance between two people, or None if they're even."""
    between = [
        debt for debt in debts if {debt.debtor_id, debt.creditor_id} == {person_a, person_b}
    ]
    balances = net_balances(between)
    return balances[0] if balances else None
