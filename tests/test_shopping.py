"""Tests for mealplan/core/shopping.py and export.py."""

from fractions import Fraction as F

import pytest

from helpers import meal, recipe
from mealplan.core.export import checklist, grocery_bot_commands
from mealplan.core.shopping import ShoppingLine, build_shopping_list, round_up_for_shopping
from mealplan.core.units import UNITS


def amounts(shopping, name):
    [line] = [line for line in shopping.to_buy + shopping.have if line.name.lower() == name.lower()]
    return line.amount_text


def test_same_unit_is_kept():
    a = recipe("A", 2, "2 tbsp butter")
    b = recipe("B", 2, "3 tbsp butter", recipe_id=2)
    assert amounts(build_shopping_list([meal(a), meal(b)]), "butter") == "5 tbsp"


def test_mixed_units_of_one_kind_are_added_exactly():
    a = recipe("A", 2, "1 cup flour")
    b = recipe("B", 2, "2 tbsp flour", recipe_id=2)
    assert amounts(build_shopping_list([meal(a), meal(b)]), "flour") == "1 1/8 cups"


def test_metric_and_us_weights_use_the_more_common_system():
    a = recipe("A", 2, "200 g butter", "100 g sugar")
    b = recipe("B", 2, "1/2 lb butter", "300g sugar", recipe_id=2)
    shopping = build_shopping_list([meal(a), meal(b)])
    assert amounts(shopping, "butter") == "427 g"  # 200 g + 226.8 g, rounded up; tie -> first seen (metric)
    assert amounts(shopping, "sugar") == "400 g"


def test_different_kinds_are_listed_side_by_side():
    a = recipe("A", 2, "2 cups flour")
    b = recipe("B", 2, "100 g flour", recipe_id=2)
    assert amounts(build_shopping_list([meal(a), meal(b)]), "flour") == "2 cups + 100 g"


def test_plurals_counts_and_rounding_up():
    a = recipe("A", 4, "3 eggs", "1 can tomatoes", "2 cloves garlic")
    b = recipe("B", 2, "1 egg", "1/2 can tomatoes", recipe_id=2)
    # B is made for 3 people: 1 1/2 eggs, 3/4 can. Totals: 4 1/2 eggs -> 5, 1 3/4 cans -> 2.
    shopping = build_shopping_list([meal(a), meal(b, servings=3)])
    assert amounts(shopping, "eggs") == "5"
    assert amounts(shopping, "tomatoes") == "2 cans"
    assert amounts(shopping, "garlic") == "2 cloves"


def test_scaling_by_servings():
    soup = recipe("Soup", 4, "1 cup lentils", "2 l stock")
    shopping = build_shopping_list([meal(soup, servings=6)])
    assert amounts(shopping, "lentils") == "1 1/2 cups"
    assert amounts(shopping, "stock") == "3 l"


def test_unmeasured_and_where_it_is_used():
    a = recipe("Tacos", 2, "salt to taste", "1 lime")
    b = recipe("Salad", 2, "1/2 tsp salt", "2 limes", recipe_id=2)
    shopping = build_shopping_list([meal(a), meal(b)])
    [salt] = [line for line in shopping.to_buy if line.name == "salt"]
    assert salt.amount_text == "1/2 tsp + some"
    assert salt.recipes == ("Tacos", "Salad")
    assert amounts(shopping, "lime") == "3"


def test_pantry_items_move_to_have():
    a = recipe("A", 2, "1 tsp salt", "2 cups rice", "1 tbsp olive oil")
    shopping = build_shopping_list([meal(a)], pantry=["Salt", "olive oil"])
    assert [line.name for line in shopping.to_buy] == ["rice"]
    assert [line.name for line in shopping.have] == ["olive oil", "salt"]


def test_same_recipe_twice_counts_twice():
    a = recipe("A", 2, "1 cup rice")
    shopping = build_shopping_list([meal(a, meal_id=1), meal(a, meal_id=2)])
    assert amounts(shopping, "rice") == "2 cups"
    assert shopping.to_buy[0].recipes == ("A",)


def test_empty_plan():
    assert build_shopping_list([]).is_empty


@pytest.mark.parametrize(
    "amount, unit, expected",
    [
        (F(3, 2), None, 2), (F(7, 4), "can", 2), (F(2), "clove", 2), (F(2268, 10), "g", 227),
        (F(1255, 1000), "kg", F(126, 100)), (F(11, 24), "cup", F(1, 2)), (F(3, 8), "cup", F(3, 8)),
        (F(1, 3), "tsp", F(1, 3)), (F(13, 12), "lb", F(5, 4)),
    ],
)
def test_round_up_for_shopping(amount, unit, expected):
    assert round_up_for_shopping(amount, UNITS[unit] if unit else None) == expected


def line(name, *amounts_):
    return ShoppingLine(key=name, name=name, amounts=amounts_, recipes=("A",), unmeasured=False)


def test_grocery_bot_commands():
    lines = [line("flour", "1 1/4 cups"), line("eggs", "5"), line("salt")]
    assert grocery_bot_commands(lines) == ["/add flour (1 1/4 cups), eggs (5), salt"]
    assert grocery_bot_commands(lines, with_amounts=False) == ["/add flour, eggs, salt"]


def test_grocery_bot_commands_respect_the_bots_limits():
    many = [line(f"item{n}", "1") for n in range(45)]
    commands = grocery_bot_commands(many)
    assert len(commands) == 3  # at most 20 items each
    assert all(len(command.removeprefix("/add ").split(", ")) <= 20 for command in commands)

    long_name = "a" * 60
    [command] = grocery_bot_commands([line(long_name, "2 cups"), line("cheese, sharp", "1 lb"), line("#7")])
    items = command.removeprefix("/add ").split(", ")
    assert items[0] == "a" * 50  # too long: amount dropped, name shortened
    assert items[1] == "cheese sharp (1 lb)"  # no commas inside an item
    assert items[2] == "item #7"  # never looks like an item number


def test_checklist():
    assert checklist([line("flour", "1 cup"), line("salt")]) == "☐ flour — 1 cup\n☐ salt"


def test_headings_are_never_bought():
    pizza = recipe("Pizza", 2, "For the dough:", "2 cups flour", "For the topping:", "1 cup cheese")
    assert sorted(line.name for line in build_shopping_list([meal(pizza)]).to_buy) == ["cheese", "flour"]
