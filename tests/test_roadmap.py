"""Tests for the ROADMAP.md tasks. They're skipped until you start a task.

How to use one:
1. Delete its @pytest.mark.skip line.
2. Run `pytest tests/test_roadmap.py -k <name>`: it fails (red), because the
   feature doesn't exist yet.
3. Write the code until it passes (green). Then run all of `pytest`.
4. Commit.

Imports are inside each test so this file loads even before the code exists.
Feel free to add more test cases as you go; these are a starting point.
"""

from datetime import date
from fractions import Fraction as F
from pathlib import Path

import pytest

MONDAY = date(2026, 12, 21)
FIXTURES = Path(__file__).parent / "fixtures"


# --- 1. Plural names when scaling (easy, core) ---


@pytest.mark.skip(reason="Roadmap 1: plural names. Delete this line to start.")
@pytest.mark.parametrize(
    "singular, plural",
    [
        ("egg", "eggs"), ("onion", "onions"), ("red bell pepper", "red bell peppers"),
        ("tomato", "tomatoes"), ("potato", "potatoes"), ("berry", "berries"),
        ("peach", "peaches"), ("box", "boxes"), ("eggs", "eggs"),
    ],
)
def test_roadmap_1_pluralize(singular, plural):
    from mealplan.core.ingredients import pluralize

    assert pluralize(singular) == plural


@pytest.mark.skip(reason="Roadmap 1: plural names. Delete this line to start.")
def test_roadmap_1_scaled_lines_use_plurals():
    from mealplan.core.ingredients import describe, parse_ingredient

    assert describe(parse_ingredient("1 egg"), F(3, 2)) == "1 1/2 eggs"
    assert describe(parse_ingredient("1 egg"), F(1, 2)) == "1/2 egg"  # one or less: unchanged
    assert describe(parse_ingredient("1 cup flour"), F(2)) == "2 cups flour"  # the unit is plural, not the name


# --- 2. Search ingredients too (easy, SQL) ---


@pytest.mark.skip(reason="Roadmap 2: search ingredients. Delete this line to start.")
def test_roadmap_2_search_finds_ingredients(planner):
    from mealplan.services.planner import RecipeForm

    planner.save_recipe(RecipeForm(name="Garlic Bread", servings="4", ingredients="1 baguette\n4 cloves garlic"))
    planner.save_recipe(RecipeForm(name="Chili", servings="4", ingredients="1 lb beef\n3 cloves garlic"))
    planner.save_recipe(RecipeForm(name="Oats", servings="1", ingredients="1 cup oats"))
    assert [recipe.name for recipe in planner.recipes("garlic")] == ["Chili", "Garlic Bread"]
    assert [recipe.name for recipe in planner.recipes("GARLIC")] == ["Chili", "Garlic Bread"]


# --- 3. "Clear this week" (easy, all layers) ---


@pytest.mark.skip(reason="Roadmap 3: clear a week. Delete this line to start.")
def test_roadmap_3_clear_a_week(planner):
    from mealplan.services.planner import RecipeForm
    from mealplan.web.app import App, Request

    recipe_id = str(planner.save_recipe(RecipeForm(name="Toast", servings="1", ingredients="1 slice bread")))
    planner.plan_meal("2026-12-21", recipe_id)
    planner.plan_meal("2026-12-27", recipe_id)
    planner.plan_meal("2026-12-28", recipe_id)  # next week: must stay

    app = App(planner, allowed_hosts={"h"}, csrf_token="t", today=lambda: MONDAY)
    response = app.handle(Request("POST", "/plan/clear", form={"csrf": "t", "week": "2026-12-21"}, headers={"host": "h"}))
    assert response.status == 303
    assert response.headers["Location"] == "/plan?week=2026-12-21&notice=cleared"
    assert planner.week(MONDAY).meal_count == 0
    assert planner.week(date(2026, 12, 28)).meal_count == 1


# --- 4. Copy last week's plan (medium, services) ---


@pytest.mark.skip(reason="Roadmap 4: copy last week. Delete this line to start.")
def test_roadmap_4_copy_previous_week(planner):
    from mealplan.services.planner import RecipeForm

    toast = str(planner.save_recipe(RecipeForm(name="Toast", servings="1", ingredients="1 slice bread")))
    planner.plan_meal("2026-12-14", toast, "2")  # the Monday before
    planner.plan_meal("2026-12-18", toast, "3")  # the Friday before

    copied = planner.copy_previous_week(MONDAY)
    assert copied == 2
    week = planner.week(MONDAY)
    assert [(day.day.weekday(), meal.servings) for day in week.days for meal in day.meals] == [(0, 2), (4, 3)]


# --- 5. Tags, with a migration (medium, databases) ---


@pytest.mark.skip(reason="Roadmap 5: tags. Delete this line to start.")
def test_roadmap_5_tags(planner, db_path):
    from mealplan.services.planner import RecipeForm
    from mealplan.storage.database import connect, latest_version, schema_version

    assert latest_version() >= 2  # you added migrations/002_tags.sql (later tasks add more)
    assert schema_version(connect(db_path)) == latest_version()

    soup = planner.save_recipe(RecipeForm(name="Soup", servings="4", ingredients="1 l stock", tags="Dinner, vegetarian"))
    planner.save_recipe(RecipeForm(name="Steak", servings="2", ingredients="2 steaks", tags="dinner"))
    assert planner.recipe(soup).tags == ("dinner", "vegetarian")  # tidy: lowercase, sorted, no repeats
    assert [recipe.name for recipe in planner.recipes(tag="vegetarian")] == ["Soup"]
    assert [recipe.name for recipe in planner.recipes(tag="dinner")] == ["Soup", "Steak"]


# --- 6. Remember ticked items (medium, databases + forms) ---


@pytest.mark.skip(reason="Roadmap 6: remember ticked items. Delete this line to start.")
def test_roadmap_6_ticked_items_are_remembered_per_week(planner):
    from mealplan.services.planner import RecipeForm

    recipe_id = str(planner.save_recipe(RecipeForm(name="Toast", servings="1", ingredients="1 slice bread\nbutter")))
    planner.plan_meal("2026-12-22", recipe_id)
    planner.plan_meal("2026-12-29", recipe_id)

    planner.set_checked(MONDAY, "bread", True)
    assert planner.shopping_list(MONDAY).checked == {"bread"}
    assert planner.shopping_list(date(2026, 12, 28)).checked == set()  # another week starts fresh
    planner.set_checked(MONDAY, "bread", False)
    assert planner.shopping_list(MONDAY).checked == set()


# --- 7. Smarter ingredient names (medium, core) ---


@pytest.mark.skip(reason="Roadmap 7: smarter names. Delete this line to start.")
@pytest.mark.parametrize(
    "line, amount, unit, name, note",
    [
        ("3 garlic cloves, minced", F(3), "clove", "garlic", "minced"),  # unit after the name
        ("2 celery stalks", F(2), "stalk", "celery", ""),
        ("Juice of 1 lemon", F(1), None, "lemon", "juice"),
        ("zest of 2 limes", F(2), None, "limes", "zest"),
    ],
)
def test_roadmap_7_smarter_names(line, amount, unit, name, note):
    from mealplan.core.ingredients import parse_ingredient

    ingredient = parse_ingredient(line)
    assert (ingredient.amount, ingredient.unit.key if ingredient.unit else None) == (amount, unit)
    assert (ingredient.name, ingredient.note) == (name, note)


# --- 8. Group the list by store aisle (medium, core) ---


@pytest.mark.skip(reason="Roadmap 8: aisles. Delete this line to start.")
@pytest.mark.parametrize(
    "name, aisle",
    [
        ("broccoli florets", "Produce"), ("red bell pepper", "Produce"), ("milk", "Dairy & eggs"),
        ("eggs", "Dairy & eggs"), ("shredded cheddar", "Dairy & eggs"), ("chicken thighs", "Meat & fish"),
        ("salmon fillets", "Meat & fish"), ("spaghetti", "Pantry"), ("soy sauce", "Pantry"), ("unobtainium", "Other"),
    ],
)
def test_roadmap_8_aisles(name, aisle):
    from mealplan.core.aisles import aisle_for

    assert aisle_for(name) == aisle


# --- 9. Import a recipe from a website (hard, APIs) ---


@pytest.mark.skip(reason="Roadmap 9: import from a website. Delete this line to start.")
def test_roadmap_9_read_recipe_data_from_a_web_page():
    from mealplan.core.recipe_web import extract_recipe

    draft = extract_recipe((FIXTURES / "recipe_page.html").read_text())
    assert draft.name == "Lemony Lentil Soup"
    assert draft.servings == 4
    assert draft.ingredient_lines[:2] == ["1 cup red lentils, rinsed", "1 onion, diced"]
    assert len(draft.ingredient_lines) == 8
    assert draft.steps.splitlines()[0] == "Soften the onion and carrots in a little oil."


@pytest.mark.skip(reason="Roadmap 9: import from a website. Delete this line to start.")
def test_roadmap_9_pages_without_recipe_data_explain_themselves():
    from mealplan.core.errors import MealPlanError
    from mealplan.core.recipe_web import extract_recipe

    with pytest.raises(MealPlanError, match="couldn't find a recipe"):
        extract_recipe("<html><body><p>Just a blog post.</p></body></html>")
