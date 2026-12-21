"""Accessibility checks on every page: what a screen reader needs to say it out loud.

- Every form control (input, select, textarea) has a name: a <label for=...>
  pointing at its id, a <label> wrapped around it, or an aria-label.
- No two elements share an id (labels find their control by id).
- Every link and button has text (or an aria-label).
- No two buttons on a page have the same name ("remove", "remove", "remove"
  tells a screen reader user nothing), and a button's spoken name contains
  the words it shows, so voice control ("click remove") finds it.
- The page says its language (<html lang="en">) and has a <title>.

Uses Python's built-in HTML parser, so it reads the pages the way a browser
would, not with string searches.
"""

from datetime import date
from html.parser import HTMLParser

import pytest

from mealplan.services.planner import RecipeForm
from mealplan.web.app import App, Request

HOST = "testhost:1"
TOKEN = "test-token"
NO_LABEL_NEEDED = {"hidden", "submit", "button"}


class PageScan(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang: str | None = None
        self.title = ""
        self.ids: list[str] = []
        self.label_targets: set[str] = set()
        self.controls: list[tuple[str, dict, bool]] = []  # (tag, attributes, inside a <label>)
        self.clickables: list[tuple[str, dict, str]] = []  # (tag, attributes, text)
        self._labels_open = 0
        self._open_clickables: list[list] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "html":
            self.lang = attrs.get("lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "label":
            self._labels_open += 1
            if "for" in attrs:
                self.label_targets.add(attrs["for"])
        elif tag in ("input", "select", "textarea"):
            self.controls.append((tag, attrs, self._labels_open > 0))
        elif tag in ("a", "button"):
            self._open_clickables.append([tag, attrs, ""])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "label":
            self._labels_open -= 1
        elif tag in ("a", "button") and self._open_clickables:
            self.clickables.append(tuple(self._open_clickables.pop()))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        for clickable in self._open_clickables:
            clickable[2] += data


def problems(html: str) -> list[str]:
    scan = PageScan()
    scan.feed(html)
    found = []
    if scan.lang != "en":
        found.append(f"<html lang> is {scan.lang!r}")
    if not scan.title.strip():
        found.append("no <title>")
    for tag, attrs, inside_label in scan.controls:
        if attrs.get("type") in NO_LABEL_NEEDED:
            continue
        if not (inside_label or attrs.get("aria-label") or attrs.get("id") in scan.label_targets):
            found.append(f"<{tag} name={attrs.get('name')!r}> has no label")
    duplicates = sorted({i for i in scan.ids if scan.ids.count(i) > 1})
    if duplicates:
        found.append(f"ids used twice: {duplicates}")
    for tag, attrs, text in scan.clickables:
        if not (text.strip() or attrs.get("aria-label")):
            found.append(f"<{tag} {attrs}> has no text")
        spoken = attrs.get("aria-label")
        if spoken and text.strip().lower() not in spoken.lower():
            found.append(f"<{tag}> shows {text.strip()!r} but is called {spoken!r}")
    names = [(attrs.get("aria-label") or text).strip().lower() for tag, attrs, text in scan.clickables if tag == "button"]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        found.append(f"buttons with the same name: {repeated}")
    return found


@pytest.fixture
def app(planner):
    pizza = planner.save_recipe(RecipeForm(
        name="Pizza", servings="2", ingredients="For the dough:\n2 cups flour\n1 tsp yeast\nTopping:\n1 cup cheese",
        steps="Mix.\nBake.", source="https://example.com/pizza",
    ))
    planner.plan_meal("2026-12-21", str(pizza))
    planner.plan_meal("2026-12-23", str(pizza), "4")
    return App(planner, allowed_hosts={HOST}, csrf_token=TOKEN, today=lambda: date(2026, 12, 23))


PAGES = [
    ("GET", "/plan", {}, {}),
    ("GET", "/plan", {"week": "2027-01-04"}, {}),  # an empty week
    ("GET", "/recipes", {}, {}),
    ("GET", "/recipes", {"q": "nothing like this"}, {}),
    ("GET", "/recipes/new", {}, {}),
    ("GET", "/recipes/1", {}, {}),
    ("GET", "/recipes/1", {"servings": "6"}, {}),
    ("GET", "/recipes/1", {"servings": "0"}, {}),  # with an error message
    ("GET", "/recipes/1/edit", {}, {}),
    ("GET", "/recipes/1/delete", {}, {}),
    ("GET", "/shopping", {}, {}),
    ("GET", "/shopping", {"week": "2027-01-04"}, {}),
    ("GET", "/pantry", {}, {}),
    ("GET", "/nope", {}, {}),  # the 404 page
    ("POST", "/recipes", {}, {"csrf": TOKEN, "name": "", "servings": "lots"}),  # the form, shown again with errors
    ("POST", "/recipes/paste", {}, {"csrf": TOKEN, "text": "Toast\nServes 2\n\n2 slices bread\n\nToast it."}),
    ("POST", "/plan", {}, {"csrf": TOKEN, "day": "2026-12-21", "recipe_id": ""}),  # the plan, shown again with an error
    ("POST", "/pantry", {}, {"csrf": TOKEN, "name": ""}),
]


@pytest.mark.parametrize("method, path, query, form", PAGES, ids=[f"{m} {p} {q or ''}" for m, p, q, _ in PAGES])
def test_every_page_can_be_read_out_loud(app, method, path, query, form):
    response = app.handle(Request(method, path, query=query, form=form, headers={"host": HOST}))
    assert response.headers["Content-Type"].startswith("text/html")
    assert problems(response.body) == []


def test_the_checker_notices_problems():
    bad = '<html><title></title><input name="q"><a href="/x"></a><p id="a"></p><p id="a"></p></html>'
    assert problems(bad) == [
        "<html lang> is None", "no <title>", "<input name='q'> has no label", "ids used twice: ['a']",
        "<a {'href': '/x'}> has no text",
    ]
    assert problems('<html lang="en"><title>T</title><button>remove</button><button>Remove</button></html>') == [
        "buttons with the same name: ['remove']"]
    assert problems('<html lang="en"><title>T</title><button aria-label="Delete salt">remove</button></html>') == [
        "<button> shows 'remove' but is called 'Delete salt'"]
    good = '<html lang="en"><title>T</title><label for="q">Search</label><input id="q" name="q"><a href="/">Home</a></html>'
    assert problems(good) == []
