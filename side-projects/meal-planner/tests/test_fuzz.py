"""Fuzz test: thousands of random requests, and none may crash the app (no 500s).

Random paths, methods, form fields and junk values (huge numbers, odd dates,
HTML, NUL characters...). Anything that produces a 500 is a crash a person
could hit. This test found the NUL-character crash (see test_planner.py).
"""

import logging
import random
from datetime import date

import pytest

from mealplan.services.planner import RecipeForm
from mealplan.web.app import App, Request

JUNK = [
    "", " ", "0", "-1", "1", "2", "4", "100", "101", "99999999999999999999", "1e9", "nan", "abc", "½", "1/0",
    "2026-12-21", "2026-02-30", "0001-01-01", "9999-12-31", "<b>x</b>", "' OR 1=1 --", "%", "_", "\x00", "\x1b[31m",
    "a" * 3000, "\r\n\r\n", "1 1/2 cups flour\n2 eggs", "2 cups", "emoji 🥕", "#7", "../../etc/passwd",
]
PATHS = [
    "/", "/plan", "/plan/1/delete", "/plan/999/delete", "/recipes", "/recipes/new", "/recipes/paste", "/recipes/1",
    "/recipes/2", "/recipes/1/edit", "/recipes/1/text", "/recipes/1/delete", "/recipes/x", "/shopping", "/pantry",
    "/pantry/delete", "/health", "/nope", "//", "/recipes/1/",
    "/plan/clear",  # roadmap task 3: once it exists, this test fuzzes it too
]
FIELDS = ["csrf", "name", "servings", "ingredients", "steps", "source", "day", "recipe_id", "week", "text", "q"]

# A valid form for each kind of POST. Junk swapped into one or two fields of a valid
# form gets past the first checks and reaches deeper code ("structure-aware" fuzzing).
VALID_FORMS = {
    "/recipes": {"name": "Soup", "servings": "2", "ingredients": "1 cup rice", "steps": "Cook.", "source": ""},
    "/recipes/1": {"name": "Soup", "servings": "2", "ingredients": "1 cup rice", "steps": "Cook.", "source": ""},
    "/recipes/paste": {"text": "Soup\nServes 2\n\n1 cup rice\n\nCook."},
    "/plan": {"day": "2026-12-21", "recipe_id": "1", "servings": "2"},
    "/plan/1/delete": {"week": "2026-12-21"},
    "/pantry": {"name": "rice"},
    "/pantry/delete": {"name": "rice"},
}


@pytest.mark.parametrize("seed", range(5))
def test_random_requests_never_crash(planner, seed):
    planner.save_recipe(RecipeForm(name="Toast", servings="2", ingredients="2 slices bread\nbutter"))
    app = App(planner, allowed_hosts={"h"}, csrf_token="t", today=lambda: date(2026, 12, 23))
    rng = random.Random(seed)
    logging.disable(logging.CRITICAL)  # crashes are logged; the assertion below reports them
    try:
        for _ in range(1500):
            method = rng.choice(["GET", "POST"])
            if method == "POST" and rng.random() < 0.5:
                path = rng.choice(sorted(VALID_FORMS))
                form = dict(VALID_FORMS[path])
                for field in rng.sample(sorted(form), min(len(form), rng.randint(1, 2))):
                    form[field] = rng.choice(JUNK)
            else:
                path = rng.choice(PATHS)
                form = {field: rng.choice(JUNK) for field in rng.sample(FIELDS, rng.randint(0, len(FIELDS)))}
            if method == "POST" and rng.random() < 0.9:
                form["csrf"] = "t"  # mostly valid tokens, so requests get past the safety check
            query = {key: rng.choice(JUNK) for key in rng.sample(["week", "q", "servings", "notice"], rng.randint(0, 2))}
            request = Request(method, path, query=query, form=form if method == "POST" else {}, headers={"host": "h"})
            response = app.handle(request)
            assert response.status < 500, f"crash: {method} {path} query={query} form={form}"
    finally:
        logging.disable(logging.NOTSET)
