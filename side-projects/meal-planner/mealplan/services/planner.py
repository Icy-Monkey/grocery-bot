"""Use cases: one method per thing a person can do. Calls core/ and storage/.

Methods take what the person typed (strings from a form) and either do the
job or raise MealPlanError with a message to show them. No HTML, no SQL here.
"""

import re
import unicodedata
from dataclasses import dataclass, fields, replace
from datetime import date, timedelta

from mealplan.core.errors import MealPlanError
from mealplan.core.export import checklist, grocery_bot_commands
from mealplan.core.ingredients import check_ingredient_lines
from mealplan.core.models import PlannedMeal, Recipe
from mealplan.core.recipe_text import parse_recipe_text, recipe_to_text
from mealplan.core.scaling import MAX_SERVINGS, check_servings, scaled_lines
from mealplan.core.shopping import ShoppingList, build_shopping_list
from mealplan.core.weeks import week_days, week_label, week_start
from mealplan.storage.store import Storage

MAX_NAME = 100
MAX_LINES = 100
MAX_STEPS = 20_000
MAX_SOURCE = 500
MAX_PANTRY_NAME = 60


@dataclass(frozen=True)
class RecipeForm:
    """The recipe form exactly as typed, so it can be shown again with an error."""

    name: str = ""
    servings: str = "4"
    ingredients: str = ""  # one per line
    steps: str = ""
    source: str = ""

    @classmethod
    def from_recipe(cls, recipe: Recipe) -> "RecipeForm":
        return cls(recipe.name, str(recipe.servings), "\n".join(recipe.ingredient_lines), recipe.steps, recipe.source)


@dataclass(frozen=True)
class ScaledRecipe:
    recipe: Recipe
    servings: int
    lines: list[str]

    @property
    def is_scaled(self) -> bool:
        return self.servings != self.recipe.servings


@dataclass(frozen=True)
class DayPlan:
    day: date
    meals: list[PlannedMeal]


@dataclass(frozen=True)
class WeekPlan:
    start: date
    label: str
    days: list[DayPlan]
    previous: date
    next: date

    @property
    def meal_count(self) -> int:
        return sum(len(day.meals) for day in self.days)


@dataclass(frozen=True)
class ShoppingReport:
    start: date
    label: str
    shopping: ShoppingList
    meal_count: int
    bot_commands: list[str]  # '/add ...' lines for the grocery bot
    checklist: str


class Planner:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    # --- Recipes ---

    def recipes(self, search: str = "") -> list[Recipe]:
        return self._storage.list_recipes(search[:MAX_NAME])

    def recipe(self, recipe_id: int) -> Recipe:
        recipe = self._storage.get_recipe(recipe_id)
        if recipe is None:
            raise MealPlanError(f"There's no recipe #{recipe_id}. It may have been deleted.")
        return recipe

    def save_recipe(self, form: RecipeForm, recipe_id: int | None = None) -> int:
        """Create a recipe (or update one) from the form. Returns its id."""
        # Every text field, so one added later (like tags) is cleaned too, never dropped.
        form = replace(form, **{f.name: _visible(v) for f in fields(form) if isinstance(v := getattr(form, f.name), str)})
        name = " ".join(form.name.split())
        if not name:
            raise MealPlanError("Give the recipe a name.")
        if len(name) > MAX_NAME:
            raise MealPlanError(f"Recipe names can be at most {MAX_NAME} characters.")
        servings = parse_servings(form.servings)
        lines = check_ingredient_lines(form.ingredients.splitlines())
        if len(lines) > MAX_LINES:
            raise MealPlanError(f"A recipe can have at most {MAX_LINES} ingredients.")
        steps = _clean_text(form.steps)
        if len(steps) > MAX_STEPS:
            raise MealPlanError(f"Steps can be at most {MAX_STEPS:,} characters.")
        source = " ".join(form.source.split())
        if len(source) > MAX_SOURCE:
            raise MealPlanError(f"The source can be at most {MAX_SOURCE} characters.")

        if recipe_id is None:
            return self._storage.add_recipe(name, servings, lines, steps, source)
        if not self._storage.update_recipe(recipe_id, name, servings, lines, steps, source):
            raise MealPlanError(f"There's no recipe #{recipe_id}. It may have been deleted.")
        return recipe_id

    def delete_recipe(self, recipe_id: int) -> str:
        """Delete a recipe (and its planned meals). Returns its name for the message."""
        recipe = self.recipe(recipe_id)
        self._storage.delete_recipe(recipe_id)
        return recipe.name

    def times_planned(self, recipe_id: int) -> int:
        return self._storage.times_planned(recipe_id)

    def draft_from_text(self, text: str) -> RecipeForm:
        """Pasted recipe text -> a filled-in form to check before saving."""
        draft = parse_recipe_text(_clean_text(_visible(text)))
        return RecipeForm(
            name=draft.name,
            servings=str(draft.servings or 4),
            ingredients="\n".join(draft.ingredient_lines),
            steps=draft.steps,
            source=draft.source,
        )

    def recipe_text(self, recipe_id: int, servings_text: str | None = None) -> str:
        """The recipe as text to share, which the paste box reads back. Scaled if asked."""
        scaled = self.scaled(recipe_id, servings_text)
        return recipe_to_text(replace(scaled.recipe, servings=scaled.servings, ingredient_lines=tuple(scaled.lines)))

    def scaled(self, recipe_id: int, servings_text: str | None = None) -> ScaledRecipe:
        recipe = self.recipe(recipe_id)
        servings = parse_servings(servings_text) if servings_text else recipe.servings
        return ScaledRecipe(recipe, servings, scaled_lines(recipe, servings))

    # --- The weekly plan ---

    def week(self, any_day: date) -> WeekPlan:
        start = week_start(any_day)
        days = week_days(start)
        meals = self._storage.meals_between(days[0], days[-1])
        return WeekPlan(
            start=start,
            label=week_label(start),
            days=[DayPlan(day, [meal for meal in meals if meal.day == day]) for day in days],
            previous=start - timedelta(weeks=1),
            next=start + timedelta(weeks=1),
        )

    def plan_meal(self, day_text: str, recipe_id_text: str, servings_text: str = "") -> date:
        """Put a recipe on a day. Blank servings means the recipe's own. Returns the day."""
        day = parse_day(day_text)
        # 1 to 9 plain digits: int() alone would accept '٣' or a number too big for SQLite.
        if not re.fullmatch(r"[0-9]{1,9}", recipe_id_text.strip()):
            raise MealPlanError("Pick a recipe to plan.")
        recipe = self.recipe(int(recipe_id_text))
        servings = parse_servings(servings_text) if servings_text.strip() else recipe.servings
        self._storage.plan_meal(day, recipe.id, servings)
        return day

    def remove_meal(self, meal_id: int) -> None:
        if not self._storage.remove_meal(meal_id):
            raise MealPlanError("That meal isn't on the plan anymore.")

    # --- Shopping ---

    def shopping_list(self, any_day: date) -> ShoppingReport:
        week = self.week(any_day)
        meals = [meal for day in week.days for meal in day.meals]
        shopping = build_shopping_list(meals, pantry=self._storage.pantry())
        return ShoppingReport(
            start=week.start,
            label=week.label,
            shopping=shopping,
            meal_count=len(meals),
            bot_commands=grocery_bot_commands(shopping.to_buy),
            checklist=checklist(shopping.to_buy),
        )

    # --- Pantry ---

    def pantry(self) -> list[str]:
        return self._storage.pantry()

    def add_to_pantry(self, name: str) -> str:
        name = " ".join(_visible(name).split()).lower()
        if not name:
            raise MealPlanError("Type something you always have, like olive oil.")
        if len(name) > MAX_PANTRY_NAME:
            raise MealPlanError(f"Pantry items can be at most {MAX_PANTRY_NAME} characters.")
        if not self._storage.add_to_pantry(name):
            raise MealPlanError(f"{name} is already in the pantry.")
        return name

    def remove_from_pantry(self, name: str) -> None:
        if not self._storage.remove_from_pantry(name):
            raise MealPlanError(f"{name} isn't in the pantry.")


def parse_servings(text: str) -> int:
    try:
        servings = int(text.strip())
    except (ValueError, AttributeError):
        raise MealPlanError(f"Servings must be a whole number from 1 to {MAX_SERVINGS}.") from None
    return check_servings(servings)


FIRST_YEAR, LAST_YEAR = 1900, 2200  # far beyond any meal plan, and safely inside what dates can do


def parse_day(text: str) -> date:
    try:
        day = date.fromisoformat(text.strip())
    except ValueError:
        raise MealPlanError("That isn't a date I understand. Use the form's date picker.") from None
    if not FIRST_YEAR <= day.year <= LAST_YEAR:
        # Year 1 or 9999 would crash "previous week"/"next week" (dates stop at those years).
        raise MealPlanError(f"Pick a date between {FIRST_YEAR} and {LAST_YEAR}.")
    return day


def _visible(text: str) -> str:
    """Remove invisible control characters (NUL, escape, ...) but keep line breaks and tabs.
    They never belong in a recipe, and SQLite's length() stops counting at a NUL."""
    return "".join(c for c in text if c in "\n\r\t" or unicodedata.category(c) != "Cc")


def _clean_text(text: str) -> str:
    """One kind of line break: browsers send \\r\\n, and some text has \\u2028
    (splitlines knows them all). No trailing spaces."""
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()
