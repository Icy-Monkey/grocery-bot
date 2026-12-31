"""Tests for core.balances.next_to_pay: who should pay for the next trip."""

from core.balances import Balance, next_to_pay


def test_nobody_owes_anything():
    assert next_to_pay([]) is None


def test_whoever_owes_the_most_overall():
    # 1 owes 3 $10; 2 owes 3 $4 and is owed $1 by 1  ->  1 owes $11 net, 2 owes $3 net
    balances = [Balance(1, 3, 1000), Balance(2, 3, 400), Balance(1, 2, 100)]
    assert next_to_pay(balances) == (1, 1100)


def test_ties_go_to_whoever_joined_first():
    assert next_to_pay([Balance(2, 1, 500), Balance(3, 1, 500)]) == (2, 500)
