"""Tests for mealplan/core/units.py."""

from fractions import Fraction as F

import pytest

from mealplan.core.units import UNITS, Dimension, best_unit, convert, split_unit


@pytest.mark.parametrize(
    "text, unit_key, rest",
    [
        ("cups flour", "cup", "flour"),
        ("cup flour", "cup", "flour"),
        ("c. flour", "cup", "flour"),
        ("Tbsp olive oil", "tbsp", "olive oil"),
        ("tablespoons butter", "tbsp", "butter"),
        ("T butter", "tbsp", "butter"),  # capital T: tablespoon
        ("t salt", "tsp", "salt"),  # small t: teaspoon
        ("tsp. salt", "tsp", "salt"),
        ("g butter", "g", "butter"),
        ("kg potatoes", "kg", "potatoes"),
        ("lbs. ground beef", "lb", "ground beef"),
        ("oz cheddar", "oz", "cheddar"),
        ("fl oz milk", "fl oz", "milk"),  # the longer spelling wins over 'oz'
        ("fluid ounces cream", "fl oz", "cream"),
        ("ml water", "ml", "water"),
        ("L stock", "l", "stock"),
        ("cloves garlic", "clove", "garlic"),
        ("tins chickpeas", "can", "chickpeas"),
        ("can (15 oz) beans", "can", "(15 oz) beans"),
        ("bunch cilantro", "bunch", "cilantro"),
        ("pkg tofu", "package", "tofu"),
    ],
)
def test_split_unit(text, unit_key, rest):
    unit, remaining = split_unit(text)
    assert (unit.key, remaining) == (unit_key, rest)


@pytest.mark.parametrize(
    "text",
    ["eggs", "large onion", "garlic cloves", "tomatoes", "cupcake liners", "T-bone steak", "lemon", "golden raisins"],
)
def test_no_unit(text):
    assert split_unit(text) == (None, text)


def test_exact_conversions():
    tsp, tbsp, cup, oz, lb, ml = (UNITS[key] for key in ("tsp", "tbsp", "cup", "oz", "lb", "ml"))
    assert convert(F(3), tsp, tbsp) == 1
    assert convert(F(16), tbsp, cup) == 1
    assert convert(F(16), oz, lb) == 1
    assert convert(F(1), cup, ml) == F("236.5882365")
    assert convert(F(2), UNITS["kg"], UNITS["g"]) == 2000


def test_count_units_and_different_dimensions_do_not_convert():
    with pytest.raises(ValueError):
        convert(F(1), UNITS["cup"], UNITS["g"])  # volume to weight needs a density
    with pytest.raises(ValueError):
        convert(F(1), UNITS["can"], UNITS["clove"])
    assert convert(F(2), UNITS["can"], UNITS["can"]) == 2


@pytest.mark.parametrize(
    "amount, unit_key, system, best",
    [
        (F(750), "ml", "metric", "ml"), (F(1500), "ml", "metric", "l"),
        (F(6), "tbsp", "us", "cup"), (F(2), "tbsp", "us", "tbsp"), (F(2), "tsp", "us", "tsp"),
        (F(500), "g", "metric", "g"), (F(2), "kg", "metric", "kg"),
        (F(12), "oz", "us", "oz"), (F(20), "oz", "us", "lb"),
    ],
)
def test_best_unit(amount, unit_key, system, best):
    unit = UNITS[unit_key]
    assert best_unit(amount * unit.to_base, unit.dimension, system).key == best


def test_labels_are_plural_above_one():
    cup = UNITS["cup"]
    assert [cup.label(F(n, 2)) for n in (1, 2, 3)] == ["cup", "cup", "cups"]
    assert UNITS["clove"].label(F(2)) == "cloves" and UNITS["tbsp"].label(F(2)) == "tbsp"
    assert UNITS["cup"].dimension is Dimension.VOLUME
