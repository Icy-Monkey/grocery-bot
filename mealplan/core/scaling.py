"""Scaling a recipe to a different number of servings."""

from fractions import Fraction

from mealplan.core.errors import MealPlanError
from mealplan.core.ingredients import Ingredient, describe, is_heading, parse_ingredient
from mealplan.core.models import Recipe

MAX_SERVINGS = 100


def check_servings(servings: int) -> int:
    if not 1 <= servings <= MAX_SERVINGS:
        raise MealPlanError(f"Servings must be between 1 and {MAX_SERVINGS}.")
    return servings


def scale_factor(recipe_servings: int, wanted_servings: int) -> Fraction:
    """A recipe for 4 made for 6 people: everything times 3/2."""
    return Fraction(check_servings(wanted_servings), check_servings(recipe_servings))


def scaled_lines(recipe: Recipe, servings: int) -> list[str]:
    """The ingredient lines for `servings` people. Unscaled lines and headings stay exactly as written."""
    factor = scale_factor(recipe.servings, servings)
    if factor == 1:
        return list(recipe.ingredient_lines)
    return [line if is_heading(line) else _scaled(parse_ingredient(line), factor) for line in recipe.ingredient_lines]


def _scaled(ingredient: Ingredient, factor: Fraction) -> str:
    return describe(ingredient, ingredient.amount * factor if ingredient.amount is not None else None)
