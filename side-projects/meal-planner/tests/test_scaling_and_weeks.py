"""Tests for mealplan/core/scaling.py and weeks.py."""

from datetime import date
from fractions import Fraction as F

import pytest

from helpers import recipe
from mealplan.core.errors import MealPlanError
from mealplan.core.scaling import scale_factor, scaled_lines
from mealplan.core.weeks import week_days, week_label, week_start

PANCAKES = recipe("Pancakes", 4, "1 1/2 cups flour", "2 eggs", "1 kg potatoes", "salt to taste", "1 cup milk, warm")


def test_scale_factor():
    assert scale_factor(4, 6) == F(3, 2)
    assert scale_factor(4, 4) == 1
    with pytest.raises(MealPlanError):
        scale_factor(4, 0)
    with pytest.raises(MealPlanError):
        scale_factor(4, 101)


def test_scaled_lines():
    assert scaled_lines(PANCAKES, 4) == list(PANCAKES.ingredient_lines)  # unchanged: exactly as typed
    assert scaled_lines(PANCAKES, 6) == [
        "2 1/4 cups flour", "3 eggs", "1.5 kg potatoes", "salt to taste", "1 1/2 cups milk, warm",
    ]
    assert scaled_lines(PANCAKES, 1)[:2] == ["3/8 cup flour", "1/2 eggs"]  # exact here; shopping rounds up


def test_thirds_stay_exact():
    thirds = recipe("Test", 3, "1/3 cup oil")
    assert scaled_lines(thirds, 9) == ["1 cup oil"]  # never 1.0000000000000002


def test_weeks():
    assert week_start(date(2026, 12, 20)) == date(2026, 12, 14)  # a Sunday belongs to the week before
    assert week_start(date(2026, 12, 21)) == date(2026, 12, 21)
    assert week_days(date(2026, 12, 21))[-1] == date(2026, 12, 27)
    assert week_label(date(2026, 12, 14)) == "Dec 14 – 20, 2026"
    assert week_label(date(2026, 11, 30)) == "Nov 30 – Dec 6, 2026"
    assert week_label(date(2026, 12, 28)) == "Dec 28, 2026 – Jan 3, 2027"


def test_headings_stay_in_place_when_scaling():
    pizza = recipe("Pizza", 2, "For the dough:", "2 cups flour", "Topping:", "1 cup cheese")
    assert scaled_lines(pizza, 4) == ["For the dough:", "4 cups flour", "Topping:", "2 cups cheese"]
