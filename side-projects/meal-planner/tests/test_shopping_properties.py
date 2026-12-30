"""Property test: for hundreds of random plans, the shopping list never says to
buy less than the recipes need, and never rounds up by a whole buying step.

Each shown amount is read back with the app's own parser and compared with
a total worked out independently here, in exact fractions.
"""

import random
from fractions import Fraction as F

import pytest

from helpers import meal, recipe
from mealplan.core.quantities import parse_leading
from mealplan.core.shopping import build_shopping_list
from mealplan.core.units import UNITS, Dimension, Unit, split_unit

UNIT_CHOICES = ["tsp", "tbsp", "cup", "fl oz", "ml", "l", "g", "kg", "oz", "lb", "clove", "can", None]
AMOUNTS = ["1/4", "1/3", "1/2", "2/3", "3/4", "1", "1 1/2", "2", "3", "5", "0.5", "250"]


def bucket(unit: Unit | None) -> str:
    """Which pile an amount adds to: all volume together, all weight together, each count unit alone."""
    if unit is None:
        return "each"
    return unit.dimension.value if unit.dimension is not Dimension.COUNT else unit.key


def base(amount: F, unit: Unit | None) -> F:
    return amount * unit.to_base if unit is not None else amount


def biggest_rounding(unit: Unit | None) -> F:
    """How much rounding up may add, in base units (ml, g, or items)."""
    if unit is None or unit.dimension is Dimension.COUNT or unit.key in ("g", "ml"):
        return F(1)
    if unit.key in ("kg", "l"):
        return F(10)  # 0.01 kg or 0.01 l
    return unit.to_base / 4  # a quarter of the US unit shown


@pytest.mark.parametrize("seed", range(400))
def test_never_buys_too_little(seed):
    rng = random.Random(seed)
    recipes, needed = [], {}
    meals = []
    for recipe_id in range(1, rng.randint(1, 4) + 1):
        servings = rng.randint(1, 8)
        lines = []
        for _ in range(rng.randint(1, 4)):
            unit_key = rng.choice(UNIT_CHOICES)
            amount_text = rng.choice(AMOUNTS)
            lines.append(f"{amount_text} {unit_key} stuff" if unit_key else f"{amount_text} stuff")
        made = recipe(f"Recipe {recipe_id}", servings, *lines, recipe_id=recipe_id)
        for _ in range(rng.randint(1, 2)):
            for_people = rng.randint(1, 12)
            meals.append(meal(made, servings=for_people, meal_id=len(meals) + 1))
            for line in lines:
                leading = parse_leading(line)
                unit, _ = split_unit(leading.rest)
                exact = base(leading.amount * F(for_people, servings), unit)
                needed[bucket(unit)] = needed.get(bucket(unit), F(0)) + exact

    [line] = build_shopping_list(meals).to_buy  # everything is called "stuff": one line
    shown = {}
    for text in line.amounts:
        leading = parse_leading(text)
        unit, rest = split_unit(leading.rest)
        assert rest == "", f"couldn't read back {text!r}"
        shown[bucket(unit)] = (base(leading.amount, unit), unit)

    assert shown.keys() == needed.keys()
    for pile, (shown_amount, unit) in shown.items():
        extra = shown_amount - needed[pile]
        assert extra >= 0, f"seed {seed}: {pile} shows {line.amount_text}, needs {needed[pile]} (too little!)"
        assert extra < biggest_rounding(unit), f"seed {seed}: {pile} rounded up too far: {line.amount_text}"
