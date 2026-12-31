"""Small builders shared by the core tests."""

from datetime import date

from mealplan.core.models import PlannedMeal, Recipe

MONDAY = date(2026, 12, 21)


def recipe(name: str, servings: int, *lines: str, recipe_id: int = 1) -> Recipe:
    return Recipe(id=recipe_id, name=name, servings=servings, ingredient_lines=lines, steps="", source="")


def meal(recipe_: Recipe, servings: int | None = None, day: date = MONDAY, meal_id: int = 1) -> PlannedMeal:
    return PlannedMeal(id=meal_id, day=day, recipe=recipe_, servings=servings or recipe_.servings)
