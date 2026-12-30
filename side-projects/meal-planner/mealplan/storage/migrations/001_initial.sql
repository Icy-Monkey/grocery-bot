-- 001: recipes, their ingredient lines, the meal plan, and the pantry list.

CREATE TABLE recipes (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    servings    INTEGER NOT NULL CHECK (servings BETWEEN 1 AND 100),
    steps       TEXT    NOT NULL DEFAULT '',
    source      TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Each ingredient exactly as typed, in order. core/ingredients.py reads them when needed.
CREATE TABLE recipe_ingredients (
    recipe_id  INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    line       TEXT    NOT NULL CHECK (length(trim(line)) > 0),
    PRIMARY KEY (recipe_id, position)
);

-- Which recipe is planned on which day (YYYY-MM-DD), for how many people.
CREATE TABLE planned_meals (
    id         INTEGER PRIMARY KEY,
    day        TEXT    NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    recipe_id  INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    servings   INTEGER NOT NULL CHECK (servings BETWEEN 1 AND 100)
);
CREATE INDEX planned_meals_by_day ON planned_meals (day);

-- Things you always have; the shopping list shows them separately.
CREATE TABLE pantry (
    name  TEXT PRIMARY KEY COLLATE NOCASE CHECK (length(trim(name)) > 0)
);
INSERT INTO pantry (name) VALUES ('salt'), ('black pepper'), ('water');
