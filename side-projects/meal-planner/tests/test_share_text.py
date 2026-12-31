"""Property test: share a recipe as text, paste that text back, and it's the same recipe.

Random recipes are built from tricky pieces: names, ingredients and steps that
look like section headings ('Method'), servings lines ('Serves 4'), sources
('Source: ...', bare web addresses), bullets and step numbers. Everything must
come back exactly, except that steps are tidied (core.recipe_text.tidy_steps).
"""

import random
from dataclasses import replace

import pytest

from mealplan.core.recipe_text import tidy_steps
from mealplan.services.planner import RecipeForm

TRICKY = [
    "Ingredients", "Ingredients:", "Method", "Steps:", "Instructions", "## Notes", "# Big heading", "Serves 4",
    "Makes 12", "2 servings", "Source: grandma", "From: the store", "https://example.com/video", "- dashed",
    "* starred", "▢ boxed", "1. numbered", "2) also numbered", "Step 3: stir", "For the sauce:", "Topping:",
    "#hashtag", "-", "Crème brûlée 🥕",
]
NAMES = ["Pancakes", "Serves 4 Pasta", "Makes 12 Cookies", "#1 Chili", "Source: Mom's", "https://example.com/soup",
         "x" * 100, *TRICKY]
INGREDIENTS = ["2 cups flour", "1 1/2 cups milk", "½ tsp salt", "salt to taste", "3 cloves garlic, minced",
               "2 (14 oz) cans tomatoes, drained", "2 eggs", *TRICKY]
STEPS = ["Preheat the oven.", "Mix\tit all.", "   indented step", "", "", "line one\u2028line two", *TRICKY]
SOURCES = ["", "", "Grandma", "https://example.com/r/1", "Source: nested", "From: a friend", "Serves 4", "Method"]


def random_form(rng: random.Random) -> RecipeForm:
    return RecipeForm(
        name=rng.choice(NAMES),
        servings=str(rng.randint(1, 100)),
        ingredients="\n".join(rng.choice(INGREDIENTS) for _ in range(rng.randint(0, 12))),
        steps="\n".join(rng.choice(STEPS) for _ in range(rng.randint(0, 12))),
        source=rng.choice(SOURCES),
    )


@pytest.mark.parametrize("seed", range(300))
def test_share_then_paste_gives_back_the_same_recipe(planner, seed):
    original = planner.recipe(planner.save_recipe(random_form(random.Random(seed))))
    text = planner.recipe_text(original.id)

    copy = planner.recipe(planner.save_recipe(planner.draft_from_text(text)))

    assert copy == replace(original, id=copy.id, steps=tidy_steps(original.steps)), text
    assert planner.recipe_text(copy.id) == text  # a second trip changes nothing at all
