"""Every database read and write. Returns core objects (Recipe, PlannedMeal), never rows."""

import sqlite3
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from mealplan.core.models import PlannedMeal, Recipe
from mealplan.storage.database import connect, migrate


class Storage:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    @classmethod
    def open(cls, path: str | Path, threaded: bool = False) -> "Storage":
        """Open (or create) the database and bring its tables up to date."""
        connection = connect(path, threaded=threaded)
        migrate(connection)
        return cls(connection)

    def close(self) -> None:
        self._connection.close()

    # --- Recipes ---

    def add_recipe(self, name: str, servings: int, lines: Sequence[str], steps: str, source: str) -> int:
        with self._connection:  # one transaction: the recipe and its lines, or nothing
            cursor = self._connection.execute(
                "INSERT INTO recipes (name, servings, steps, source) VALUES (?, ?, ?, ?)",
                (name, servings, steps, source),
            )
            self._write_lines(cursor.lastrowid, lines)
        return cursor.lastrowid

    def update_recipe(
        self, recipe_id: int, name: str, servings: int, lines: Sequence[str], steps: str, source: str
    ) -> bool:
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE recipes SET name = ?, servings = ?, steps = ?, source = ?,"
                " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                (name, servings, steps, source, recipe_id),
            )
            if cursor.rowcount == 0:
                return False
            self._connection.execute("DELETE FROM recipe_ingredients WHERE recipe_id = ?", (recipe_id,))
            self._write_lines(recipe_id, lines)
        return True

    def delete_recipe(self, recipe_id: int) -> bool:
        with self._connection:  # its lines and planned meals go too (ON DELETE CASCADE)
            cursor = self._connection.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
        return cursor.rowcount > 0

    def get_recipe(self, recipe_id: int) -> Recipe | None:
        if not 0 < recipe_id < 2**63:  # SQLite integers stop there; bigger can't exist (and would crash)
            return None
        recipes = self._load_recipes("WHERE id = ?", (recipe_id,))
        return recipes[0] if recipes else None

    def list_recipes(self, search: str = "") -> list[Recipe]:
        """All recipes by name, or those whose name contains `search` (any capitalization)."""
        if not search.strip():
            return self._load_recipes("", ())
        # In LIKE, % and _ are wildcards; escape them so a search for "50%" means "50%".
        pattern = "%" + search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self._load_recipes("WHERE name LIKE ? ESCAPE '\\'", (pattern,))

    def times_planned(self, recipe_id: int) -> int:
        return self._connection.execute(
            "SELECT COUNT(*) FROM planned_meals WHERE recipe_id = ?", (recipe_id,)
        ).fetchone()[0]

    # --- The plan ---

    def plan_meal(self, day: date, recipe_id: int, servings: int) -> int:
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO planned_meals (day, recipe_id, servings) VALUES (?, ?, ?)",
                (day.isoformat(), recipe_id, servings),
            )
        return cursor.lastrowid

    def remove_meal(self, meal_id: int) -> bool:
        with self._connection:
            cursor = self._connection.execute("DELETE FROM planned_meals WHERE id = ?", (meal_id,))
        return cursor.rowcount > 0

    def meals_between(self, first: date, last: date) -> list[PlannedMeal]:
        """Planned meals from `first` to `last`, both included, in day order."""
        rows = self._connection.execute(
            "SELECT id, day, recipe_id, servings FROM planned_meals WHERE day BETWEEN ? AND ? ORDER BY day, id",
            (first.isoformat(), last.isoformat()),
        ).fetchall()
        recipe_ids = sorted({row["recipe_id"] for row in rows})
        recipes = {
            recipe.id: recipe
            for recipe in self._load_recipes(
                f"WHERE id IN ({', '.join('?' * len(recipe_ids))})", tuple(recipe_ids)
            )
        } if recipe_ids else {}
        return [
            PlannedMeal(id=row["id"], day=date.fromisoformat(row["day"]), recipe=recipes[row["recipe_id"]],
                        servings=row["servings"])
            for row in rows
        ]

    # --- Pantry ---

    def pantry(self) -> list[str]:
        return [row["name"] for row in self._connection.execute("SELECT name FROM pantry ORDER BY name")]

    def add_to_pantry(self, name: str) -> bool:
        """False if it's already there (any capitalization)."""
        with self._connection:
            cursor = self._connection.execute("INSERT OR IGNORE INTO pantry (name) VALUES (?)", (name,))
        return cursor.rowcount > 0

    def remove_from_pantry(self, name: str) -> bool:
        with self._connection:
            cursor = self._connection.execute("DELETE FROM pantry WHERE name = ?", (name,))
        return cursor.rowcount > 0

    # --- Helpers ---

    def _write_lines(self, recipe_id: int, lines: Sequence[str]) -> None:
        self._connection.executemany(
            "INSERT INTO recipe_ingredients (recipe_id, position, line) VALUES (?, ?, ?)",
            [(recipe_id, position, line) for position, line in enumerate(lines)],
        )

    def _load_recipes(self, where: str, params: tuple) -> list[Recipe]:
        """Recipes plus their lines in two queries (not one query per recipe)."""
        rows = self._connection.execute(
            f"SELECT id, name, servings, steps, source FROM recipes {where} ORDER BY name COLLATE NOCASE, id",
            params,
        ).fetchall()
        if not rows:
            return []
        ids = [row["id"] for row in rows]
        lines: dict[int, list[str]] = {recipe_id: [] for recipe_id in ids}
        for line in self._connection.execute(
            f"SELECT recipe_id, line FROM recipe_ingredients WHERE recipe_id IN ({', '.join('?' * len(ids))})"
            " ORDER BY recipe_id, position",
            ids,
        ):
            lines[line["recipe_id"]].append(line["line"])
        return [
            Recipe(id=row["id"], name=row["name"], servings=row["servings"],
                   ingredient_lines=tuple(lines[row["id"]]), steps=row["steps"], source=row["source"])
            for row in rows
        ]
