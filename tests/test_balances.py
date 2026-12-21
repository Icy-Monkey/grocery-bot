"""Tests for core/balances.py: netting debts between people."""

from core.balances import Balance, balance_between, net_balances
from core.models import Debt

JACKSON, SAM, ALEX = 1, 2, 3


def debt(debtor, creditor, cents, settled=False, debt_id=0):
    return Debt(debt_id, trip_id=1, debtor_id=debtor, creditor_id=creditor,
                amount_cents=cents, settled=settled)


def test_spec_example_nets_out():
    """Sam owes Jackson $10 and Jackson owes Sam $4: Sam owes Jackson $6."""
    debts = [debt(SAM, JACKSON, 1000), debt(JACKSON, SAM, 400)]

    assert net_balances(debts) == [Balance(debtor_id=SAM, creditor_id=JACKSON, amount_cents=600)]


def test_debts_add_up_across_trips():
    debts = [debt(SAM, JACKSON, 334), debt(SAM, JACKSON, 500)]

    assert net_balances(debts) == [Balance(SAM, JACKSON, 834)]


def test_even_pairs_disappear():
    assert net_balances([debt(SAM, JACKSON, 500), debt(JACKSON, SAM, 500)]) == []


def test_settled_debts_are_ignored():
    assert net_balances([debt(SAM, JACKSON, 500, settled=True)]) == []


def test_pairs_are_netted_separately():
    debts = [debt(JACKSON, SAM, 334), debt(ALEX, SAM, 333), debt(SAM, ALEX, 100)]

    assert net_balances(debts) == [Balance(JACKSON, SAM, 334), Balance(ALEX, SAM, 233)]


def test_nothing_owed():
    assert net_balances([]) == []
    assert balance_between([], JACKSON, SAM) is None


def test_balance_between_two_people_only():
    debts = [debt(SAM, JACKSON, 1000), debt(JACKSON, SAM, 400), debt(ALEX, JACKSON, 999)]

    assert balance_between(debts, JACKSON, SAM) == Balance(SAM, JACKSON, 600)


def test_totals_for_one_person():
    from core.balances import PersonTotals, totals_for

    balances = [Balance(JACKSON, SAM, 334), Balance(ALEX, JACKSON, 500), Balance(ALEX, SAM, 100)]

    assert totals_for(balances, JACKSON) == PersonTotals(owes_cents=334, owed_cents=500)
    assert totals_for(balances, SAM) == PersonTotals(owes_cents=0, owed_cents=434)
    assert totals_for([], JACKSON) == PersonTotals(owes_cents=0, owed_cents=0)


def test_outstanding_ignores_settled_debts():
    from core.balances import outstanding_cents

    debts = [debt(SAM, JACKSON, 334), debt(ALEX, JACKSON, 333, settled=True)]

    assert outstanding_cents(debts) == 334


# --- Partial paybacks ---


def payment(payer, payee, cents, settled=False):
    from core.models import Payment

    return Payment(0, payer_id=payer, payee_id=payee, amount_cents=cents, settled=settled)


def test_payback_reduces_what_you_owe():
    debts = [debt(JACKSON, SAM, 1000)]

    assert net_balances(debts, [payment(JACKSON, SAM, 400)]) == [Balance(JACKSON, SAM, 600)]


def test_payback_of_everything_leaves_nothing():
    assert net_balances([debt(JACKSON, SAM, 1000)], [payment(JACKSON, SAM, 1000)]) == []


def test_settled_paybacks_are_ignored():
    debts = [debt(JACKSON, SAM, 1000)]

    assert net_balances(debts, [payment(JACKSON, SAM, 400, settled=True)]) == [Balance(JACKSON, SAM, 1000)]


def test_payback_only_affects_its_own_pair():
    debts = [debt(JACKSON, SAM, 1000), debt(ALEX, SAM, 500)]
    payments = [payment(JACKSON, SAM, 250)]

    assert balance_between(debts, JACKSON, SAM, payments) == Balance(JACKSON, SAM, 750)
    assert balance_between(debts, ALEX, SAM, payments) == Balance(ALEX, SAM, 500)
