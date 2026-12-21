"""The app's data, as plain Python objects. Storage turns database rows into these."""

from dataclasses import dataclass
from datetime import date

from mealplan.core.ingredients import Ingredient, parse_ingredient


@dataclass(frozen=True)
class Recipe:
    id: int
    name: str
    servings: int  # how many people the amounts as written feed
    ingredient_lines: tuple[str, ...]  # exactly as typed; parsed when needed
    steps: str
    source: str  # where it came from: a book, a website, a roommate

    @property
    def ingredients(self) -> list[Ingredient]:
        return [parse_ingredient(line) for line in self.ingredient_lines]


@dataclass(frozen=True)
class PlannedMeal:
    id: int
    day: date
    recipe: Recipe
    servings: int  # how many people this meal is for (may differ from the recipe)
