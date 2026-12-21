"""Tests for mealplan/core/recipe_text.py: pasting a recipe."""

import pytest

from mealplan.core.errors import MealPlanError
from mealplan.core.models import Recipe
from mealplan.core.recipe_text import parse_recipe_text, recipe_to_text, tidy_steps

WITH_HEADINGS = """
# Weeknight Chili

A cozy pot of chili for a cold night.
Serves: 6
Source: Sam's notebook

Ingredients
▢ 1 lb ground beef
▢ 1 onion, diced
For the toppings:
▢ 1 cup shredded cheddar

Instructions
1. Brown the beef with the onion.
2. Simmer for 30 minutes.
"""

WITHOUT_HEADINGS = """Overnight Oats
2 servings

1 cup rolled oats
1 cup milk
2 tbsp maple syrup
pinch of salt

Stir everything together in a jar.

Leave it in the fridge overnight.
"""


def test_recipe_with_headings():
    draft = parse_recipe_text(WITH_HEADINGS)
    assert draft.name == "Weeknight Chili"
    assert draft.servings == 6
    assert draft.source == "Sam's notebook"
    # "For the toppings:" is kept as a heading (shown, never bought): see is_heading.
    assert draft.ingredient_lines == ["1 lb ground beef", "1 onion, diced", "For the toppings:", "1 cup shredded cheddar"]
    assert draft.steps == (
        "A cozy pot of chili for a cold night.\n\nBrown the beef with the onion.\nSimmer for 30 minutes."
    )


def test_recipe_without_headings():
    draft = parse_recipe_text(WITHOUT_HEADINGS)
    assert (draft.name, draft.servings) == ("Overnight Oats", 2)
    assert draft.ingredient_lines == ["1 cup rolled oats", "1 cup milk", "2 tbsp maple syrup", "pinch of salt"]
    assert draft.steps == "Stir everything together in a jar.\n\nLeave it in the fridge overnight."


def test_a_bare_url_becomes_the_source():
    draft = parse_recipe_text("Toast\nhttps://example.com/toast\n\n2 slices bread\n\nToast it.")
    assert draft.source == "https://example.com/toast"
    assert draft.ingredient_lines == ["2 slices bread"]


def test_text_with_no_ingredients_keeps_everything_as_steps():
    draft = parse_recipe_text("Grandma's soup\n\nAsk grandma.\nShe knows.")
    assert draft.ingredient_lines == []
    assert draft.steps == "Ask grandma.\nShe knows."
    assert draft.servings is None


def test_odd_amounts_do_not_stop_the_import():
    draft = parse_recipe_text("Odd\n\n1/0 of something weird\n\n2 eggs\n1 cup milk")
    assert draft.ingredient_lines == ["2 eggs", "1 cup milk"]


@pytest.mark.parametrize("text", ["", "   \n\n  ", "x" * 20_001])
def test_empty_or_huge_text_is_refused(text):
    with pytest.raises(MealPlanError):
        parse_recipe_text(text)


def test_a_recipe_written_out_as_text():
    chili = Recipe(
        id=1, name="Weeknight Chili", servings=6, ingredient_lines=("1 lb ground beef", "For the toppings:", "1 cup cheddar"),
        steps="Brown the beef.\nSimmer.\n\nServe hot.", source="Sam's notebook",
    )
    assert recipe_to_text(chili) == (
        "# Weeknight Chili\nServes 6\nSource: Sam's notebook\n\n"
        "## Ingredients\n- 1 lb ground beef\n- For the toppings:\n- 1 cup cheddar\n\n"
        "## Steps\n1. Brown the beef.\n2. Simmer.\n\n3. Serve hot.\n"
    )
    draft = parse_recipe_text(recipe_to_text(chili))
    assert (draft.name, draft.servings, draft.source, draft.steps) == ("Weeknight Chili", 6, "Sam's notebook", chili.steps)
    assert draft.ingredient_lines == list(chili.ingredient_lines)


def test_tidy_steps():
    assert tidy_steps("  Mix.  \n\n\n\n   Bake.\n\n") == "Mix.\n\nBake."
    assert tidy_steps("one\u2028two") == "one\ntwo"
    assert tidy_steps(tidy_steps(" a\n\n\n b ")) == tidy_steps(" a\n\n\n b ")  # tidying twice changes nothing

