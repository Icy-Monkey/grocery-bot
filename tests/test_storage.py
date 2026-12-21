"""Tests for mealplan/storage."""

import sqlite3
from datetime import date

import pytest

from mealplan.storage.database import connect, latest_version, migrate, schema_version

MONDAY = date(2026, 12, 21)


def test_new_database_is_fully_migrated(storage, db_path):
    assert schema_version(connect(db_path)) == latest_version()  # never a fixed number: migrations get added


def test_migrating_twice_changes_nothing(db_path):
    connection = connect(db_path)
    migrate(connection)
    migrate(connection)
    assert schema_version(connection) == latest_version()


def test_recipe_round_trip(storage):
    recipe_id = storage.add_recipe("Pancakes", 4, ["1 1/2 cups flour", "2 eggs"], "Mix.\nCook.", "Mom")
    recipe = storage.get_recipe(recipe_id)
    assert (recipe.name, recipe.servings, recipe.steps, recipe.source) == ("Pancakes", 4, "Mix.\nCook.", "Mom")
    assert recipe.ingredient_lines == ("1 1/2 cups flour", "2 eggs")  # order kept


def test_ids_too_big_for_sqlite_are_simply_not_found(storage):
    assert storage.get_recipe(2**63) is None
    assert storage.get_recipe(99999999999999999999) is None


def test_update_replaces_the_lines(storage):
    recipe_id = storage.add_recipe("Toast", 1, ["1 slice bread", "butter"], "", "")
    assert storage.update_recipe(recipe_id, "Better toast", 2, ["2 slices bread"], "Toast it.", "")
    recipe = storage.get_recipe(recipe_id)
    assert (recipe.name, recipe.servings, recipe.ingredient_lines) == ("Better toast", 2, ("2 slices bread",))
    assert not storage.update_recipe(999, "Nope", 1, [], "", "")


def test_list_and_search(storage):
    for name in ["banana bread", "Chili", "apple pie", "50% whole wheat bread"]:
        storage.add_recipe(name, 4, ["1 cup flour"], "", "")
    assert [r.name for r in storage.list_recipes()] == ["50% whole wheat bread", "apple pie", "banana bread", "Chili"]
    assert [r.name for r in storage.list_recipes("BREAD")] == ["50% whole wheat bread", "banana bread"]
    assert [r.name for r in storage.list_recipes("50%")] == ["50% whole wheat bread"]  # % isn't a wildcard
    assert [r.name for r in storage.list_recipes("_")] == []  # neither is _


def test_plan_and_cascade_delete(storage):
    chili = storage.add_recipe("Chili", 6, ["1 lb beef"], "", "")
    toast = storage.add_recipe("Toast", 1, ["1 slice bread"], "", "")
    first = storage.plan_meal(MONDAY, chili, 4)
    storage.plan_meal(date(2026, 12, 23), toast, 2)
    storage.plan_meal(date(2026, 12, 28), chili, 6)  # next week

    week = storage.meals_between(MONDAY, date(2026, 12, 27))
    assert [(m.day.day, m.recipe.name, m.servings) for m in week] == [(21, "Chili", 4), (23, "Toast", 2)]
    assert storage.times_planned(chili) == 2

    assert storage.delete_recipe(chili)
    assert [m.recipe.name for m in storage.meals_between(MONDAY, date(2026, 12, 31))] == ["Toast"]
    assert not storage.remove_meal(first)  # already gone with its recipe


def test_pantry(storage):
    assert storage.pantry() == ["black pepper", "salt", "water"]  # starts with the basics
    assert storage.add_to_pantry("Olive oil")
    assert not storage.add_to_pantry("olive OIL")  # already there, any capitalization
    assert storage.remove_from_pantry("OLIVE OIL")
    assert "Olive oil" not in storage.pantry()


@pytest.mark.parametrize(
    "sql, params",
    [
        ("INSERT INTO recipes (name, servings) VALUES (?, ?)", ("  ", 2)),
        ("INSERT INTO recipes (name, servings) VALUES (?, ?)", ("Soup", 0)),
        ("INSERT INTO recipes (name, servings) VALUES (?, ?)", ("Soup", 101)),
        ("INSERT INTO planned_meals (day, recipe_id, servings) VALUES (?, ?, ?)", ("next tuesday", 1, 2)),
        ("INSERT INTO planned_meals (day, recipe_id, servings) VALUES (?, ?, ?)", ("2026-12-21", 999, 2)),
    ],
)
def test_the_database_guards_its_own_rules(storage, db_path, sql, params):
    storage.add_recipe("Soup", 2, ["1 l stock"], "", "")
    connection = connect(db_path)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(sql, params)
