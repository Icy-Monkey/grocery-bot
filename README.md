# Meal planner

Plan the week's meals with your roommates and get **one shopping list** with
everything added up: 1 cup + 2 tbsp of flour across two recipes becomes
"1 1/8 cups flour". Then paste the list into the grocery bot with ready-made
`/add` commands.

A local web app: it runs on your computer, and your recipes stay in a file
next to it. Python standard library only (pytest for the tests).

## Try it

```bash
cd meal-planner
source venv/bin/activate          # first time: python3 -m venv venv && pip install -r requirements-dev.txt
python3 -m mealplan.demo demo.db  # seven recipes and a planned week
python3 -m mealplan --db demo.db
```

Open http://127.0.0.1:8770. Without `--db`, it uses `mealplan.db` (created
on first start). Stop it with Ctrl-C.

## What it does

| Page | What you can do |
|---|---|
| **Plan** | See a week (Monday to Sunday), add recipes to days for any number of people, move between weeks |
| **Recipes** | Add, edit, delete and search recipes. **Paste** a recipe from a website or notes and it fills in the form. Scale any recipe ("make it for 6"). **Share as text**: a friend pastes it into their own planner. See how each ingredient line was read |
| **Shopping** | The week's ingredients, added up and rounded up to what you can buy; a "you probably have" section; `/add` lines for the grocery bot; a plain checklist |
| **Pantry** | Things you always have (salt, oil...), shown separately on the list |

## How the shopping list adds things up

- Amounts are exact fractions (`Fraction`), never floats, so 1/3 cup tripled
  is exactly 1 cup. (Same idea as cents in grocery-bot.)
- The same unit everywhere stays: 2 tbsp + 3 tbsp = **5 tbsp**.
- Different units of the same kind add exactly, then show in a readable unit:
  1 cup + 2 tbsp = **1 1/8 cups**; 200 g + 1/2 lb = **427 g**.
- Different kinds (cups and grams of flour) can't add without a density, so
  they're shown side by side: **2 cups + 100 g**.
- Rounded **up** to what you can buy: 1 1/2 eggs → 2, 1 3/4 cans → 2 cans.
  Recipe pages still show exact amounts.
- "Eggs" and "egg" are the same ingredient (see `name_key`).
- A line ending in a colon, like **For the sauce:**, is a heading: the recipe
  page shows it in bold, and it's never bought or scaled (see `is_heading`).

## How it's built

```
mealplan/
  core/       parsing amounts, units, ingredient lines and pasted recipes;
              scaling; the shopping list; exports. Plain Python only.
  storage/    SQLite + numbered migrations (same design as grocery-bot)
  services/   one method per use case: save a recipe, plan a meal, ...
  web/        pages (HTML), routing and safety checks, the HTTP server
  __main__.py start the app      demo.py   make a demo database
tests/        one file per module; test_architecture.py enforces the layers
docs/decisions/  why things are the way they are
ROADMAP.md    what to build next, each with a ready-made test
```

Layer rules (enforced by `tests/test_architecture.py`): `web` → `services` →
`core` + `storage`. `core` never touches the database or the web.

## Safety

It's a local app without logins, but any website you visit could still try
to send it forms. So: every form carries a secret token (CSRF protection),
the `Host` header must match (DNS rebinding protection), data only changes
on POST, everything shown is HTML-escaped, and pages forbid scripts (it has
none). By default it only listens on this computer (127.0.0.1). Details:
`docs/decisions/0004-web-safety.md`.

## Tests

```bash
pytest            # about 975 tests, under two seconds
```

Most are ordinary examples. A few kinds are worth knowing about:

| File | Kind | What it checks |
|---|---|---|
| `test_shopping_properties.py` | property test, 400 random weeks | the list never buys too little, or rounds up too far |
| `test_share_text.py` | property test, 300 random recipes | Share as text, then paste: the same recipe comes back |
| `test_fuzz.py` | fuzz test, 7,500 random requests | no request crashes the app (it found two real crashes) |
| `test_accessibility.py` | every page, read like a browser | labels, unique ids, buttons a screen reader can tell apart |
| `test_architecture.py` | reads the source code | the layers only import what they're allowed to |

## Next

See [ROADMAP.md](ROADMAP.md): ten tasks from easy to hard, each with a test
that's switched off until you start it.
