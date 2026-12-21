# Roadmap: what to build next

Each task has a test in `tests/test_roadmap.py`, switched off with
`@pytest.mark.skip`. To start a task:

1. Make a branch: `git switch -c feature/plural-names`
2. Delete the task's `@pytest.mark.skip` line(s).
3. `pytest tests/test_roadmap.py -k roadmap_1` → it fails. That's the goal
   written down as code.
4. Write the code until it passes, then run all of `pytest`.
5. Commit, and merge the branch when you're happy.

Every one of these tests has been checked: quick solutions to tasks 1–9
made all of them pass together (with the existing tests), and were then
deleted so you can write your own. So if a test seems impossible, it isn't;
re-read it, or ask for a hint.

Tasks go roughly from easy to hard. Each says which layers it touches, so
you practise the layer rules (see `CLAUDE.md`). Ask Claude for hints, not
answers, if you want the practice.

---

## 1. Plural names when scaling · easy · core

Scaling "1 egg" to 6 servings shows **"1 1/2 egg"**. Write
`pluralize(name)` in `core/ingredients.py` and use it in `describe()` when
the amount is more than 1 and there's no unit (with a unit, the *unit* is
plural: "2 cups flour").

- Learn: string rules, and why tests with many cases (`parametrize`) help.
- Hint: the last word is the one that changes ("red bell pepper**s**").
  Endings to handle: `s/x/z/ch/sh` → `+es`, consonant + `y` → `ies`,
  `o` → `oes` (tomato, potato). A word that already ends in `s` stays.

## 2. Search ingredients too · easy · storage (SQL)

`/recipes?q=garlic` only matches names. Make it also find recipes with
garlic in an ingredient line.

- Learn: SQL subqueries (`EXISTS`) or `JOIN` + `DISTINCT`.
- Hint: keep the `%`/`_` escaping in `Storage.list_recipes`. Test it in the
  `sqlite3` shell first: `sqlite3 demo.db`, then try your query.

## 3. "Clear this week" · easy · all layers

A button on the plan page that removes every meal of the shown week.

- Learn: one feature through every layer: storage (one `DELETE ... WHERE day
  BETWEEN ? AND ?`), services (a method), web (a route + a `post_button`).
- Hint: it changes data, so it must be POST with the CSRF token (use
  `post_button`), then redirect with `notice=cleared`. Add `"cleared"` to
  `NOTICES` in `web/pages.py`. A confirmation step is a nice touch.

## 4. Copy last week's plan · medium · services

Most weeks look like the last one. `Planner.copy_previous_week(any_day)`
copies each meal of the week before to the same weekday this week, with the
same servings, and returns how many it copied. Then add a button.

- Learn: date math with `timedelta`, reusing existing storage methods.
- Think about: what if this week already has meals? (Decide, and write a
  test for your decision.)

## 5. Tags · medium · databases

Tags like "vegetarian" or "quick", typed as `dinner, vegetarian` in the
recipe form, and `/recipes?tag=vegetarian` to filter.

- Learn: **migrations**. Add `storage/migrations/002_tags.sql` with a
  `recipe_tags (recipe_id, tag)` table (a *many-to-many* link: a recipe has
  many tags, a tag has many recipes). Existing databases upgrade themselves
  on the next start: that's what `PRAGMA user_version` is for.
- Touches: `RecipeForm` gets `tags`, `Recipe` gets `tags`, storage reads and
  writes them in the same transaction as the recipe, the form gets a field.
- Hint: `ON DELETE CASCADE`, and a `PRIMARY KEY (recipe_id, tag)`.
- Bonus: **Share as text** doesn't include tags yet. Add a `Tags: dinner,
  vegetarian` line to `recipe_to_text`, teach `parse_recipe_text` to read it,
  and add tags to `random_form` in `tests/test_share_text.py`: that test then
  checks your change on 300 random recipes.

## 6. Remember ticked items · medium · databases + forms

Shopping checkboxes reset on reload. Save them per week.

- Learn: a table keyed by `(week_start, ingredient key)`; forms without
  JavaScript (each item becomes a small POST form with a "✓" button).
- Touches: migration 003, `Planner.set_checked(...)`, `ShoppingReport.checked`,
  and the shopping page.

## 7. Smarter ingredient names · medium · core

"3 garlic cloves" and "2 cloves garlic" should add up to 5 cloves of garlic,
but today they're two different lines. Same for "Juice of 1 lemon".

- Learn: parsing in stages; how one fix can break another case (run all the
  ingredient tests often).
- Hint: after reading the name, check whether its last word is a count unit
  (`split_unit` works on the *start* of text; you may want a helper for the
  end). For "juice of"/"zest of", move that part into the note.
- Heads-up: `tests/test_ingredients.py` has a case saying "Juice of 1 lemon"
  is *not* understood. This task changes that on purpose, so update that
  case too. Changing a test is fine when the behaviour changes on purpose;
  say so in the commit message.

## 8. Shopping list by aisle · medium · core + web

Group the list into Produce, Dairy & eggs, Meat & fish, Pantry, Other, so
you walk the store once.

- Learn: lookup tables, keeping data (which words mean which aisle) separate
  from logic.
- Hint: `core/aisles.py` with a dict of keywords per aisle; match on the
  ingredient's *key*. Unknown → "Other". Then show sections on the page.

## 9. Import a recipe from a website · hard · APIs

Paste a link, get the recipe. Most recipe sites include machine-readable
**schema.org Recipe** data (JSON-LD) in a `<script type="application/ld+json">`.
`tests/fixtures/recipe_page.html` is an example page.

- Step 1 (tested, no internet): `core/recipe_web.py` with
  `extract_recipe(html) -> RecipeDraft`, using `html.parser` (standard
  library) to find the script, and `json` to read it. The data can be one
  object, a list, or an `@graph`; find the item whose `@type` is `Recipe`.
- Step 2: fetching. A service method downloads the page with
  `urllib.request` (timeout! size limit! only `http`/`https` links), then
  calls `extract_recipe`. A form on the new-recipe page sends the link.
- Learn: HTTP clients, JSON, defensive parsing (`recipeYield` can be `"4"`,
  `4`, `["4", "4 servings"]`...), why network code is kept out of `core/`.

## 10. Send the list straight to the grocery bot · hard · integration

Today you copy `/add ...` lines into Discord. Instead, put the items
straight onto the bot's list.

- This is design first: there's no test yet. Write a short note in
  `docs/decisions/` before coding.
- Options: (a) call grocery-bot's `services/` from here, like
  `grocery-dashboard` reads its data; (b) a small "import" command in
  grocery-bot that reads a file this app exports.
- Questions to answer: two programs writing one SQLite file (look up
  `busy_timeout` and WAL mode); which Discord server's list; who "added"
  the items; what happens if the bot isn't on the same computer.

---

Ideas without tests yet: a "lunch" slot, recipe photos (file uploads),
nutrition, a print-friendly shopping page (`@media print` in the CSS),
metric/US unit preference, sharing the app with roommates on the home
network (needs a login first!).
