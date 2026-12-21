"""Tests for mealplan/services/planner.py: the use cases."""

from datetime import date

import pytest

from mealplan.core.errors import MealPlanError
from mealplan.services.planner import RecipeForm

MONDAY = date(2026, 12, 21)
PANCAKES = RecipeForm(
    name="  Pancakes ", servings="4", ingredients="1 1/2 cups flour\r\n\r\n2 eggs\r\n1 cup milk\r\n",
    steps="Mix.  \r\nCook on a hot pan.\r\n", source="Mom",
)


def test_save_and_read_a_recipe(planner):
    recipe_id = planner.save_recipe(PANCAKES)
    recipe = planner.recipe(recipe_id)
    assert recipe.name == "Pancakes"
    assert recipe.ingredient_lines == ("1 1/2 cups flour", "2 eggs", "1 cup milk")  # blank lines dropped
    assert recipe.steps == "Mix.\nCook on a hot pan."  # \r\n from the browser cleaned up


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"name": "   "}, "Give the recipe a name"),
        ({"name": "x" * 101}, "at most 100"),
        ({"servings": "four"}, "whole number"),
        ({"servings": "0"}, "between 1 and 100"),
        ({"ingredients": "2 cups"}, "no ingredient"),
        ({"ingredients": "\n".join(["1 egg"] * 101)}, "at most 100 ingredients"),
        ({"steps": "x" * 20_001}, "Steps can be at most"),
    ],
)
def test_recipe_form_problems_are_explained(planner, changes, message):
    form = RecipeForm(**{**PANCAKES.__dict__, **changes})
    with pytest.raises(MealPlanError, match=message):
        planner.save_recipe(form)


def test_update_and_delete(planner):
    recipe_id = planner.save_recipe(PANCAKES)
    planner.save_recipe(RecipeForm(name="Crepes", servings="2", ingredients="1 cup flour"), recipe_id)
    assert planner.recipe(recipe_id).name == "Crepes"
    assert planner.delete_recipe(recipe_id) == "Crepes"
    with pytest.raises(MealPlanError, match="no recipe"):
        planner.recipe(recipe_id)
    with pytest.raises(MealPlanError, match="no recipe"):
        planner.save_recipe(PANCAKES, recipe_id)


def test_form_from_recipe_round_trips(planner):
    recipe = planner.recipe(planner.save_recipe(PANCAKES))
    again = planner.recipe(planner.save_recipe(RecipeForm.from_recipe(recipe)))
    assert (again.name, again.servings, again.ingredient_lines, again.steps, again.source) == (
        recipe.name, recipe.servings, recipe.ingredient_lines, recipe.steps, recipe.source,
    )


def test_scaled_view(planner):
    recipe_id = planner.save_recipe(PANCAKES)
    assert not planner.scaled(recipe_id).is_scaled
    doubled = planner.scaled(recipe_id, "8")
    assert doubled.is_scaled and doubled.lines == ["3 cups flour", "4 eggs", "2 cups milk"]
    with pytest.raises(MealPlanError):
        planner.scaled(recipe_id, "lots")


def test_draft_from_pasted_text(planner):
    form = planner.draft_from_text("Toast\r\nServes 2\r\n\r\n2 slices bread\r\nbutter\r\n\r\nToast. Butter.")
    assert (form.name, form.servings, form.ingredients, form.steps) == (
        "Toast", "2", "2 slices bread\nbutter", "Toast. Butter.",
    )


def test_week_plan_and_shopping_list(planner):
    pancakes = planner.save_recipe(PANCAKES)
    planner.plan_meal("2026-12-21", str(pancakes), "")  # blank: the recipe's own 4 servings
    planner.plan_meal("2026-12-27", str(pancakes), "2")  # Sunday, same week
    planner.plan_meal("2026-12-28", str(pancakes), "4")  # next week: not on this list

    week = planner.week(date(2026, 12, 24))  # any day of the week works
    assert week.start == MONDAY and week.meal_count == 2
    assert [len(day.meals) for day in week.days] == [1, 0, 0, 0, 0, 0, 1]
    assert (week.previous, week.next) == (date(2026, 12, 14), date(2026, 12, 28))

    report = planner.shopping_list(MONDAY)
    lines = {line.name: line.amount_text for line in report.shopping.to_buy}
    assert lines == {"flour": "2 1/4 cups", "eggs": "3", "milk": "1 1/2 cups"}
    assert report.bot_commands == ["/add eggs (3), flour (2 1/4 cups), milk (1 1/2 cups)"]
    assert report.checklist.startswith("☐ eggs — 3")


def test_plan_problems(planner):
    recipe_id = str(planner.save_recipe(PANCAKES))
    with pytest.raises(MealPlanError, match="date"):
        planner.plan_meal("next tuesday", recipe_id)
    with pytest.raises(MealPlanError, match="Pick a recipe"):
        planner.plan_meal("2026-12-21", "")
    with pytest.raises(MealPlanError, match="no recipe"):
        planner.plan_meal("2026-12-21", "999")
    for odd in ["99999999999999999999", "٣", "1.0", "-1", " "]:  # found by the fuzz test: huge ids crashed SQLite
        with pytest.raises(MealPlanError):
            planner.plan_meal("2026-12-21", odd)
    with pytest.raises(MealPlanError, match="isn't on the plan"):
        planner.remove_meal(12345)


def test_pantry(planner):
    assert planner.add_to_pantry("  Olive   Oil ") == "olive oil"
    with pytest.raises(MealPlanError, match="already"):
        planner.add_to_pantry("olive oil")
    recipe_id = planner.save_recipe(RecipeForm(name="Salad", servings="2", ingredients="2 tbsp olive oil\n1 lettuce"))
    planner.plan_meal("2026-12-21", str(recipe_id))
    report = planner.shopping_list(MONDAY)
    assert [line.name for line in report.shopping.to_buy] == ["lettuce"]
    assert [line.name for line in report.shopping.have] == ["olive oil"]
    planner.remove_from_pantry("olive oil")
    with pytest.raises(MealPlanError, match="isn't in the pantry"):
        planner.remove_from_pantry("olive oil")


def test_any_kind_of_line_break_splits_steps(planner):
    recipe_id = planner.save_recipe(RecipeForm(name="Toast", servings="2", steps="Toast it.\u2028Butter it.\r\nEat."))
    assert planner.recipe(recipe_id).steps == "Toast it.\nButter it.\nEat."


def test_invisible_control_characters_are_removed(planner):
    # SQLite's length() stops at a NUL character, so "\x00" looked empty to the database
    # and crashed the save. Found by the fuzz test.
    recipe_id = planner.save_recipe(RecipeForm(name="Toa\x00st\x1b", servings="2", ingredients="2 slices\x00 bread\n\x00"))
    recipe = planner.recipe(recipe_id)
    assert (recipe.name, recipe.ingredient_lines) == ("Toast", ("2 slices bread",))
    with pytest.raises(MealPlanError, match="Give the recipe a name"):
        planner.save_recipe(RecipeForm(name="\x00", servings="2"))
    assert planner.add_to_pantry("ri\x00ce") == "rice"
