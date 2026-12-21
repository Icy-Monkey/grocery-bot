"""Routing and safety checks for the web app.

App works on plain Request/Response objects, so tests call App.handle()
directly, with no network. web/server.py connects it to real HTTP.

Safety, because this app changes data and any website you visit could try to
send it forms:
- Every form carries a secret token (CSRF token) only this app's pages know.
  A POST without it is refused. Other sites can't read our pages, so they
  can't learn it. Origin / Sec-Fetch-Site headers are checked too.
- The Host header must be the address the app runs at (stops DNS rebinding).
- Data only changes on POST, never on a plain link (GET).
- After a successful POST, the browser is redirected (303), so reloading the
  page doesn't submit the form twice ("Post/Redirect/Get").
"""

import hmac
import logging
import re
import secrets
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date

from mealplan.core.errors import MealPlanError
from mealplan.services.planner import Planner, RecipeForm, parse_day
from mealplan.web import pages

log = logging.getLogger(__name__)

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; frame-ancestors 'none';"
        " base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: Mapping[str, str] = field(default_factory=dict)
    form: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)  # names in lowercase


@dataclass(frozen=True)
class Response:
    status: int
    body: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)


class NotFound(Exception):
    pass


def html(body: str, status: int = 200) -> Response:
    return Response(status, body, {"Content-Type": "text/html; charset=utf-8"})


def redirect(location: str) -> Response:
    return Response(303, "", {"Location": location})


class App:
    def __init__(
        self,
        planner: Planner,
        allowed_hosts: set[str],
        csrf_token: str | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.planner = planner
        self.allowed_hosts = allowed_hosts
        self.csrf_token = csrf_token or secrets.token_urlsafe(32)  # new every start
        self.today = today
        R = re.compile
        # (method, path pattern, handler). Numbers are at most 9 digits: bigger ones
        # don't fit in a database integer and would crash instead of saying "not found".
        self._routes: list[tuple[str, re.Pattern[str], Callable[..., Response]]] = [
            ("GET", R(r"/"), self.home),
            ("GET", R(r"/health"), self.health),
            ("GET", R(r"/plan"), self.plan_page),
            ("POST", R(r"/plan"), self.plan_add),
            ("POST", R(r"/plan/(\d{1,9})/delete"), self.plan_remove),
            ("GET", R(r"/recipes"), self.recipe_list),
            ("POST", R(r"/recipes"), self.recipe_create),
            ("GET", R(r"/recipes/new"), self.recipe_new),
            ("POST", R(r"/recipes/paste"), self.recipe_paste),
            ("GET", R(r"/recipes/(\d{1,9})"), self.recipe_view),
            ("POST", R(r"/recipes/(\d{1,9})"), self.recipe_update),
            ("GET", R(r"/recipes/(\d{1,9})/edit"), self.recipe_edit),
            ("GET", R(r"/recipes/(\d{1,9})/text"), self.recipe_text),
            ("GET", R(r"/recipes/(\d{1,9})/delete"), self.recipe_delete_confirm),
            ("POST", R(r"/recipes/(\d{1,9})/delete"), self.recipe_delete),
            ("GET", R(r"/shopping"), self.shopping),
            ("GET", R(r"/pantry"), self.pantry_page),
            ("POST", R(r"/pantry"), self.pantry_add),
            ("POST", R(r"/pantry/delete"), self.pantry_remove),
        ]

    # --- The front door ---

    def handle(self, request: Request) -> Response:
        if request.headers.get("host", "") not in self.allowed_hosts:
            return self._error(400, "This address isn't allowed. Open the app at the address it printed when it started.")
        path = request.path.rstrip("/") or "/"
        other_methods = []
        for method, pattern, handler in self._routes:
            match = pattern.fullmatch(path)
            if match is None:
                continue
            if method != request.method:
                other_methods.append(method)
                continue
            if method == "POST" and not self._from_this_app(request):
                return self._error(403, "That form didn't come from this app, or the page was open too long. Reload it and try again.")
            try:
                return handler(request, *(int(group) for group in match.groups()))
            except NotFound as error:
                return self._error(404, str(error))
            except MealPlanError as error:
                return self._error(400, str(error))
            except Exception:
                log.exception("Request failed: %s %s", request.method, request.path)
                return self._error(500, "Something went wrong on our side. The details are in the terminal running the app.")
        if other_methods:
            response = self._error(405, "This address can't be used that way.")
            return Response(405, response.body, {**response.headers, "Allow": ", ".join(sorted(set(other_methods)))})
        return self._error(404, "There's no page at this address.")

    def _from_this_app(self, request: Request) -> bool:
        given = request.form.get("csrf", "").encode()
        token_ok = hmac.compare_digest(given, self.csrf_token.encode())  # constant time: no timing hints
        origin = request.headers.get("origin")
        origin_ok = origin is None or origin == f"http://{request.headers.get('host', '')}"
        site_ok = request.headers.get("sec-fetch-site") in (None, "same-origin", "none")
        return token_ok and origin_ok and site_ok

    def _error(self, status: int, message: str) -> Response:
        return html(pages.error_page(status, message), status)

    # --- Pages ---

    def home(self, request: Request) -> Response:
        return redirect("/plan")

    def health(self, request: Request) -> Response:
        return Response(200, "ok", {"Content-Type": "text/plain; charset=utf-8"})

    def plan_page(self, request: Request, *, error: str = "", status: int = 200, week_of: date | None = None) -> Response:
        day = week_of or self._week_param(request)
        body = pages.plan_page(
            self.planner.week(day), self.planner.recipes(), self.today(), self.csrf_token,
            notice=self._notice(request), error=error,
        )
        return html(body, status)

    def plan_add(self, request: Request) -> Response:
        try:
            day = self.planner.plan_meal(
                request.form.get("day", ""), request.form.get("recipe_id", ""), request.form.get("servings", "")
            )
        except MealPlanError as error:
            return self.plan_page(request, error=str(error), status=422, week_of=_day_or_none(request.form.get("day")) or self.today())
        return redirect(f"/plan?week={day.isoformat()}&notice=planned#day-{day.isoformat()}")

    def plan_remove(self, request: Request, meal_id: int) -> Response:
        week_of = _day_or_none(request.form.get("week")) or self.today()
        try:
            self.planner.remove_meal(meal_id)
        except MealPlanError as error:
            return self.plan_page(request, error=str(error), status=422, week_of=week_of)
        return redirect(f"/plan?week={week_of.isoformat()}&notice=unplanned")

    def recipe_list(self, request: Request) -> Response:
        search = request.query.get("q", "")
        return html(pages.recipes_page(self.planner.recipes(search), search, notice=self._notice(request)))

    def recipe_new(self, request: Request) -> Response:
        return html(pages.recipe_form_page(RecipeForm(), self.csrf_token))

    def recipe_paste(self, request: Request) -> Response:
        text = request.form.get("text", "")
        try:
            form = self.planner.draft_from_text(text)
        except MealPlanError as error:
            return html(pages.recipe_form_page(RecipeForm(), self.csrf_token, error=str(error), paste=text), 422)
        return html(pages.recipe_form_page(form, self.csrf_token, paste=text))

    def recipe_create(self, request: Request) -> Response:
        form = _recipe_form(request)
        try:
            recipe_id = self.planner.save_recipe(form)
        except MealPlanError as error:
            return html(pages.recipe_form_page(form, self.csrf_token, error=str(error)), 422)
        return redirect(f"/recipes/{recipe_id}?notice=saved")

    def recipe_view(self, request: Request, recipe_id: int) -> Response:
        self._recipe(recipe_id)
        error = ""
        try:
            scaled = self.planner.scaled(recipe_id, request.query.get("servings") or None)
        except MealPlanError as problem:
            scaled, error = self.planner.scaled(recipe_id), str(problem)
        body = pages.recipe_page(
            scaled, self.planner.times_planned(recipe_id), self.today(), self.csrf_token,
            notice=self._notice(request), error=error,
        )
        return html(body)

    def recipe_edit(self, request: Request, recipe_id: int) -> Response:
        form = RecipeForm.from_recipe(self._recipe(recipe_id))
        return html(pages.recipe_form_page(form, self.csrf_token, recipe_id=recipe_id))

    def recipe_update(self, request: Request, recipe_id: int) -> Response:
        self._recipe(recipe_id)
        form = _recipe_form(request)
        try:
            self.planner.save_recipe(form, recipe_id)
        except MealPlanError as error:
            return html(pages.recipe_form_page(form, self.csrf_token, recipe_id=recipe_id, error=str(error)), 422)
        return redirect(f"/recipes/{recipe_id}?notice=saved")

    def recipe_text(self, request: Request, recipe_id: int) -> Response:
        recipe = self._recipe(recipe_id)
        text = self.planner.recipe_text(recipe_id, request.query.get("servings") or None)
        headers = {
            "Content-Type": "text/plain; charset=utf-8",  # shown as text, never run as a page (nosniff)
            "Content-Disposition": f'inline; filename="{_filename(recipe.name)}.txt"',
        }
        return Response(200, text, headers)

    def recipe_delete_confirm(self, request: Request, recipe_id: int) -> Response:
        recipe = self._recipe(recipe_id)
        return html(pages.delete_page(recipe, self.planner.times_planned(recipe_id), self.csrf_token))

    def recipe_delete(self, request: Request, recipe_id: int) -> Response:
        self._recipe(recipe_id)
        self.planner.delete_recipe(recipe_id)
        return redirect("/recipes?notice=deleted")

    def shopping(self, request: Request) -> Response:
        return html(pages.shopping_page(self.planner.shopping_list(self._week_param(request)), self.today()))

    def pantry_page(self, request: Request, *, error: str = "", status: int = 200, typed: str = "") -> Response:
        body = pages.pantry_page(self.planner.pantry(), self.csrf_token, notice=self._notice(request), error=error, typed=typed)
        return html(body, status)

    def pantry_add(self, request: Request) -> Response:
        name = request.form.get("name", "")
        try:
            self.planner.add_to_pantry(name)
        except MealPlanError as error:
            return self.pantry_page(request, error=str(error), status=422, typed=name)
        return redirect("/pantry?notice=pantry-added")

    def pantry_remove(self, request: Request) -> Response:
        try:
            self.planner.remove_from_pantry(request.form.get("name", ""))
        except MealPlanError as error:
            return self.pantry_page(request, error=str(error), status=422)
        return redirect("/pantry?notice=pantry-removed")

    # --- Helpers ---

    def _recipe(self, recipe_id: int):
        try:
            return self.planner.recipe(recipe_id)
        except MealPlanError as error:
            raise NotFound(str(error)) from None

    def _week_param(self, request: Request) -> date:
        text = request.query.get("week", "")
        return parse_day(text) if text else self.today()

    def _notice(self, request: Request) -> str:
        return pages.notice_text(request.query.get("notice", "")) if request.method == "GET" else ""


def _recipe_form(request: Request) -> RecipeForm:
    form = request.form
    return RecipeForm(
        name=form.get("name", ""), servings=form.get("servings", ""), ingredients=form.get("ingredients", ""),
        steps=form.get("steps", ""), source=form.get("source", ""),
    )


def _filename(name: str) -> str:
    """'Crème Brûlée!' -> 'creme-brulee': safe inside a header and on any computer."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower())[:60].strip("-") or "recipe"


def _day_or_none(text: str | None) -> date | None:
    try:
        return parse_day(text or "")
    except MealPlanError:
        return None
