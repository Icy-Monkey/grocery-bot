"""Tests for mealplan/web/app.py, through App.handle (no network)."""

from datetime import date

import pytest

from mealplan.web.app import App, Request

HOST = "testhost:1"
TOKEN = "test-token"
WEDNESDAY = date(2026, 12, 23)


@pytest.fixture
def app(planner):
    return App(planner, allowed_hosts={HOST}, csrf_token=TOKEN, today=lambda: WEDNESDAY)


def get(app, path, **query):
    return app.handle(Request("GET", path, query={k: str(v) for k, v in query.items()}, headers={"host": HOST}))


def post(app, path, form=None, token=TOKEN, **headers):
    fields = {"csrf": token, **(form or {})}
    return app.handle(Request("POST", path, form=fields, headers={"host": HOST, **headers}))


def add_pancakes(app, **changes):
    form = {"name": "Pancakes", "servings": "4", "ingredients": "1 1/2 cups flour\n2 eggs\nsalt to taste",
            "steps": "Mix.\nCook.", "source": "https://example.com/pancakes", **changes}
    return post(app, "/recipes", form)


# --- Basics ---


def test_home_redirects_to_the_plan(app):
    response = get(app, "/")
    assert (response.status, response.headers["Location"]) == (303, "/plan")


def test_health(app):
    assert get(app, "/health").body == "ok"


def test_unknown_pages_and_methods(app):
    assert get(app, "/nope").status == 404
    assert get(app, "/recipes/1234567890").status == 404  # too many digits: never reaches the database
    response = get(app, "/pantry/delete")
    assert response.status == 405 and response.headers["Allow"] == "POST"


def test_pages_have_an_icon_and_a_print_layout(app):
    body = get(app, "/plan").body
    assert '<link rel="icon" href="data:image/svg+xml,' in body
    assert "@media print" in body


def test_trailing_slashes_are_fine(app):
    assert get(app, "/recipes/").status == 200


# --- Safety ---


def test_wrong_host_is_refused(app):
    response = app.handle(Request("GET", "/plan", headers={"host": "evil.example:1"}))
    assert response.status == 400


@pytest.mark.parametrize(
    "token, headers",
    [
        ("", {}),  # no token
        ("guess", {}),  # wrong token
        ("ünïcode", {}),  # odd characters must be refused, not crash
        (TOKEN, {"origin": "http://evil.example"}),  # right token, but sent by another site
        (TOKEN, {"sec-fetch-site": "cross-site"}),
    ],
)
def test_forms_from_elsewhere_are_refused(app, planner, token, headers):
    response = post(app, "/pantry", {"name": "caviar"}, token=token, **headers)
    assert response.status == 403
    assert "caviar" not in planner.pantry()


def test_forms_from_this_app_are_accepted(app, planner):
    response = post(app, "/pantry", {"name": "rice"}, origin=f"http://{HOST}", **{"sec-fetch-site": "same-origin"})
    assert response.status == 303
    assert "rice" in planner.pantry()


def test_names_are_escaped_everywhere(app):
    response = add_pancakes(app, name="<script>alert(1)</script>", source="javascript:alert(1)")
    recipe_page = get(app, response.headers["Location"].split("?")[0])
    for body in (recipe_page.body, get(app, "/recipes").body):
        assert "<script>alert(1)</script>" not in body
        assert "&lt;script&gt;" in body
    assert 'href="javascript:' not in recipe_page.body  # only http(s) sources become links


def test_notices_only_show_fixed_messages(app):
    assert "Hacked" not in get(app, "/recipes", notice="Hacked!").body
    assert "Recipe deleted." in get(app, "/recipes", notice="deleted").body


# --- Recipes ---


def test_create_view_edit_delete(app, planner):
    created = add_pancakes(app)
    assert created.status == 303 and created.headers["Location"] == "/recipes/1?notice=saved"

    page = get(app, "/recipes/1", notice="saved").body
    assert "Pancakes" in page and "Recipe saved." in page
    assert '<a href="https://example.com/pancakes" rel="noopener noreferrer">' in page
    assert "1 1/2 cups flour" in page

    edit = get(app, "/recipes/1/edit").body
    assert "1 1/2 cups flour\n2 eggs" in edit  # textarea holds the lines as typed
    assert post(app, "/recipes/1", {"name": "Fluffy pancakes", "servings": "4", "ingredients": "2 cups flour"}).status == 303
    assert planner.recipe(1).name == "Fluffy pancakes"

    assert "can't be undone" in get(app, "/recipes/1/delete").body
    deleted = post(app, "/recipes/1/delete")
    assert (deleted.status, deleted.headers["Location"]) == (303, "/recipes?notice=deleted")
    assert get(app, "/recipes/1").status == 404


def test_form_errors_keep_what_was_typed(app):
    response = add_pancakes(app, servings="lots", ingredients="2 cups flour\n3 eggs")
    assert response.status == 422
    assert "Servings must be a whole number" in response.body
    assert "2 cups flour\n3 eggs" in response.body and 'value="lots"' in response.body


def test_scaling_on_the_recipe_page(app):
    add_pancakes(app)
    page = get(app, "/recipes/1", servings=8).body
    assert "3 cups flour" in page and "Scaled from 4 to 8 servings" in page
    bad = get(app, "/recipes/1", servings="0")
    assert bad.status == 200 and "between 1 and 100" in bad.body and "1 1/2 cups flour" in bad.body


def test_ingredient_headings_are_shown_as_headings_and_not_counted(app):
    add_pancakes(app, ingredients="For the batter:\n1 1/2 cups flour\n2 eggs\nTo serve:\nmaple syrup")
    page = get(app, "/recipes/1").body
    assert '<li class="group">For the batter:</li>' in page and '<li class="group">To serve:</li>' in page
    assert "<td>for the batter:</td>" not in page  # not in the "how these were read" table
    assert "3 ingredients" in get(app, "/recipes").body


def test_share_as_text_then_paste_it_back(app):
    add_pancakes(app, ingredients="For the batter:\n1 1/2 cups flour\n2 eggs")
    shared = get(app, "/recipes/1/text")
    assert shared.status == 200 and shared.headers["Content-Type"] == "text/plain; charset=utf-8"
    assert shared.headers["Content-Disposition"] == 'inline; filename="pancakes.txt"'
    assert shared.body.startswith("# Pancakes\nServes 4\nSource: https://example.com/pancakes\n")
    pasted = post(app, "/recipes/paste", {"text": shared.body}).body
    assert 'value="Pancakes"' in pasted and ">For the batter:\n1 1/2 cups flour\n2 eggs</textarea>" in pasted


def test_share_a_scaled_recipe(app):
    add_pancakes(app)
    assert 'href="/recipes/1/text"' in get(app, "/recipes/1").body
    assert 'href="/recipes/1/text?servings=8"' in get(app, "/recipes/1", servings=8).body
    scaled = get(app, "/recipes/1/text", servings=8).body
    assert "Serves 8" in scaled and "- 3 cups flour" in scaled
    assert get(app, "/recipes/1/text", servings="0").status == 400
    assert get(app, "/recipes/99/text").status == 404


@pytest.mark.parametrize("name, filename", [
    ("Crème Brûlée!", "creme-brulee.txt"), ("🥕🥕", "recipe.txt"), ('Say "hi"; X: y', "say-hi-x-y.txt"),
])
def test_shared_file_names_are_safe(app, name, filename):
    add_pancakes(app, name=name)
    assert get(app, "/recipes/1/text").headers["Content-Disposition"] == f'inline; filename="{filename}"'


def test_paste_fills_in_the_form(app):
    response = post(app, "/recipes/paste", {"text": "Toast\nServes 2\n\n2 slices bread\n\nToast it."})
    assert response.status == 200
    assert 'value="Toast"' in response.body and ">2 slices bread</textarea>" in response.body
    assert post(app, "/recipes/paste", {"text": "   "}).status == 422


def test_search(app):
    add_pancakes(app)
    add_pancakes(app, name="Chili")
    page = get(app, "/recipes", q="chil").body
    assert "Chili" in page and "Pancakes" not in page
    assert "No recipe names contain" in get(app, "/recipes", q="zzz").body


# --- Plan and shopping ---


def test_plan_a_meal_and_shop_for_it(app):
    add_pancakes(app)
    planned = post(app, "/plan", {"day": "2026-12-24", "recipe_id": "1", "servings": "8"})
    assert planned.status == 303
    assert planned.headers["Location"] == "/plan?week=2026-12-24&notice=planned#day-2026-12-24"

    week = get(app, "/plan", week="2026-12-24").body
    assert "Pancakes" in week and "for 8" in week and "Dec 21 – 27, 2026" in week
    assert 'class="card day today"' in week  # Wednesday is highlighted

    shopping = get(app, "/shopping", week="2026-12-21").body
    assert "/add eggs (4), flour (3 cups)" in shopping
    assert "salt" in shopping and "You probably have" in shopping  # salt is in the starting pantry


def test_plan_errors_show_on_the_plan_page(app):
    add_pancakes(app)
    response = post(app, "/plan", {"day": "2026-12-24", "recipe_id": "1", "servings": "500"})
    assert response.status == 422 and "between 1 and 100" in response.body
    assert get(app, "/plan", week="not-a-date").status == 400
    for extreme in ("0001-01-01", "9999-12-31"):  # used to crash computing the next/previous week
        assert get(app, "/plan", week=extreme).status == 400
        assert get(app, "/shopping", week=extreme).status == 400


def test_remove_a_planned_meal(app, planner):
    add_pancakes(app)
    post(app, "/plan", {"day": "2026-12-24", "recipe_id": "1"})
    [meal] = planner.week(WEDNESDAY).days[3].meals
    removed = post(app, f"/plan/{meal.id}/delete", {"week": "2026-12-21"})
    assert (removed.status, removed.headers["Location"]) == (303, "/plan?week=2026-12-21&notice=unplanned")
    assert post(app, f"/plan/{meal.id}/delete", {"week": "2026-12-21"}).status == 422  # already gone


def test_empty_week_shopping(app):
    assert "Nothing is planned this week" in get(app, "/shopping").body


# --- Pantry ---


def test_pantry_add_and_remove(app, planner):
    assert post(app, "/pantry", {"name": "Olive Oil"}).headers["Location"] == "/pantry?notice=pantry-added"
    duplicate = post(app, "/pantry", {"name": "olive oil"})
    assert duplicate.status == 422 and "already in the pantry" in duplicate.body
    assert post(app, "/pantry/delete", {"name": "olive oil"}).status == 303
    assert "olive oil" not in planner.pantry()


def test_unexpected_errors_become_a_500_page(app, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(app.planner, "week", broken)
    response = get(app, "/plan")
    assert response.status == 500 and "disk on fire" not in response.body  # details stay in the log
