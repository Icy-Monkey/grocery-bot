# Side projects

Two small apps that live beside the grocery bot. Each folder is a separate
project: its own README, its own tests, its own `venv`. The bot's own tests
(`pytest` in the repo root) don't run these.

| Folder | What it is |
|---|---|
| [meal-planner](meal-planner/) | A web app for recipes and a weekly meal plan, which makes one combined shopping list. Meant for you to finish: see its [ROADMAP](meal-planner/ROADMAP.md). |
| [grocery-dashboard](grocery-dashboard/) | A read-only web page showing the grocery bot's database: balances, trips, charts. Uses the bot's own code from this repo. |

## Setting one up on a new computer

Python's `venv` folders are never committed (they're big and specific to one
computer), so make one per app the first time:

```bash
cd side-projects/meal-planner          # or grocery-dashboard
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt    # only pytest: the apps use the standard library
pytest
```

Both apps were separate Git repos at first and were moved here with
`git subtree add`, so `git log side-projects/meal-planner` still shows their
whole history.
