"""Tests for mealplan/core/ingredients.py."""

from fractions import Fraction as F

import pytest

from mealplan.core.errors import MealPlanError
from mealplan.core.ingredients import check_ingredient_lines, describe, is_heading, name_key, parse_ingredient


@pytest.mark.parametrize(
    "line, amount, unit, name, note",
    [
        ("2 cups flour", F(2), "cup", "flour", ""),
        ("2 cups all-purpose flour, sifted", F(2), "cup", "all-purpose flour", "sifted"),
        ("1 1/2 lb chicken thighs", F(3, 2), "lb", "chicken thighs", ""),
        ("½ tsp salt", F(1, 2), "tsp", "salt", ""),
        ("3 eggs", F(3), None, "eggs", ""),
        ("1 large onion, diced", F(1), None, "onion", "large, diced"),
        ("1 large head garlic", F(1), "head", "garlic", "large"),
        ("2 (14 oz) cans diced tomatoes, drained", F(2), "can", "diced tomatoes", "14 oz, drained"),
        ("1 can (15 oz) black beans", F(1), "can", "black beans", "15 oz"),
        ("1 cup of rice", F(1), "cup", "rice", ""),
        ("1 heaping tbsp sugar", F(1), "tbsp", "sugar", "heaping"),
        ("200g butter (softened)", F(200), "g", "butter", "softened"),
        ("2-3 cloves garlic, minced", F(3), "clove", "garlic", "minced"),
        ("a pinch of salt", F(1), "pinch", "salt", ""),
        ("salt to taste", None, None, "salt", "to taste"),
        ("Salt, to taste", None, None, "Salt", "to taste"),
        ("fresh parsley for garnish", None, None, "fresh parsley", "for garnish"),
        ("- 1 cup milk", F(1), "cup", "milk", ""),
        ("▢ 2 tbsp olive oil", F(2), "tbsp", "olive oil", ""),
        ("• 4 tortillas", F(4), None, "tortillas", ""),
        ("Juice of 1 lemon", None, None, "Juice of 1 lemon", ""),  # not understood: all in the name
    ],
)
def test_parse_ingredient(line, amount, unit, name, note):
    ingredient = parse_ingredient(line)
    assert ingredient.amount == amount
    assert (ingredient.unit.key if ingredient.unit else None) == unit
    assert (ingredient.name, ingredient.note) == (name, note)
    assert ingredient.line == line


@pytest.mark.parametrize(
    "first, second",
    [
        ("eggs", "Egg"), ("tomatoes", "tomato"), ("Cherry Tomatoes", "cherry tomato"),
        ("berries", "berry"), ("cookies", "cookie"), ("potatoes", "potato"), ("boxes", "box"),
        ("peaches", "peach"), ("limes", "lime"), ("cheeses", "cheese"), ("glasses", "glass"),
        ("kiwis", "kiwi"), ("anchovies", "anchovy"), ("radishes", "radish"),
    ],
)
def test_singular_and_plural_share_a_key(first, second):
    assert name_key(first) == name_key(second)


@pytest.mark.parametrize("name", ["asparagus", "hummus", "couscous", "swiss chard", "peas", "rice"])
def test_keys_never_crash_and_stay_stable(name):
    assert name_key(name) == name_key(name.upper())


def test_different_foods_keep_different_keys():
    keys = {name_key(n) for n in ["lime", "lemon", "pea", "peach", "date", "egg", "green onion", "onion"]}
    assert len(keys) == 8


def test_describe_with_a_scaled_amount():
    ingredient = parse_ingredient("1 cup flour, sifted")
    assert describe(ingredient) == "1 cup flour, sifted"
    assert describe(ingredient, F(3, 2)) == "1 1/2 cups flour, sifted"
    assert describe(parse_ingredient("3 eggs"), F(6)) == "6 eggs"
    assert describe(parse_ingredient("salt to taste"), F(2)) == "salt to taste"  # nothing to scale


def test_check_ingredient_lines():
    assert check_ingredient_lines(["  2 cups   flour ", "", "3 eggs"]) == ["2 cups flour", "3 eggs"]
    with pytest.raises(MealPlanError, match="no ingredient"):
        check_ingredient_lines(["2 cups"])
    with pytest.raises(MealPlanError, match="divides by zero"):
        check_ingredient_lines(["1/0 cup sugar"])
    with pytest.raises(MealPlanError, match="at most 200"):
        check_ingredient_lines(["x" * 201])


def test_a_line_ending_in_a_colon_is_a_heading():
    assert is_heading("For the sauce:") and is_heading("  Topping: ")
    assert not is_heading("2 cups flour") and not is_heading("Salt: a pinch")
    # Headings are allowed in a recipe even though they name nothing to buy.
    assert check_ingredient_lines(["For the dough:", "2 cups  flour", "", "Filling:"]) == [
        "For the dough:", "2 cups flour", "Filling:"]
