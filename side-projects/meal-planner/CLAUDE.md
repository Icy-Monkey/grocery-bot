# CLAUDE.md: How Claude works with Jackson on meal-planner

## About me
Second-year CS student. I know Python and C. I'm new to Git, databases,
APIs, testing, and coding with AI. My goal is to learn, not just get working code.

## Rules
1. **Explain your reasoning.** Before making a change, say what you'll do and
   why. If there were other options, briefly say why you picked this one.
2. **Define new terms.** The first time a new term comes up, define it in one
   or two plain sentences.
3. **Keep changes small.** One idea per change, small enough that I can read
   the whole diff. Stop after each step so I can review it before you go on.
4. **Never commit secrets.** Tokens, passwords, and API keys live only in
   `.env`, which is in `.gitignore`. Check what's staged before every commit.
5. **Ask before adding libraries.** Before adding any dependency, tell me what
   it does, why we need it, and whether the standard library could do the job.
   Wait for my yes. (Runtime is standard library only; pytest is for tests.)
6. **Check my understanding.** After each task, ask me 2–3 short questions
   about what we just did. Don't give the answers until I've tried.

## Architecture rules
- Everything lives in the `mealplan/` package (so it never clashes with
  grocery-bot's top-level `core/` if both are imported; see docs/decisions/0001).
- `mealplan/core/`: parsing, units, scaling, the shopping list. Plain Python only.
- `mealplan/storage/`: SQLite and migrations. No web.
- `mealplan/services/`: one method per use case. Calls core and storage. No web, no SQL.
- `mealplan/web/`: HTTP and HTML only. Calls services. No SQL, no math.
- User-fixable problems raise `mealplan.core.errors.MealPlanError`.
- `tests/test_architecture.py` enforces the import rules. Don't weaken it.
- Quantities are exact `Fraction`s, never floats (like cents in grocery-bot).
- Design choices get a short note in `docs/decisions/`.

## Working on it
- Roadmap of tasks to build next: `ROADMAP.md`. Each task has a skipped test
  in `tests/test_roadmap.py`: remove the skip, watch it fail, make it pass.
- Use `python3` inside the venv: `source venv/bin/activate`
- Run tests: `pytest` · Run the app: `python3 -m mealplan`
