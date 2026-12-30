"""Every page of the app, as HTML strings. Data in, HTML out: no SQL, no math."""

from datetime import date, timedelta

from mealplan.core.ingredients import is_heading
from mealplan.core.models import Recipe
from mealplan.core.quantities import format_amount
from mealplan.services.planner import RecipeForm, ScaledRecipe, ShoppingReport, WeekPlan
from mealplan.web.html import csrf_field, e, page, post_button

NOTICES = {
    "saved": "Recipe saved.",
    "deleted": "Recipe deleted.",
    "planned": "Added to the plan.",
    "unplanned": "Removed from the plan.",
    "pantry-added": "Added to the pantry.",
    "pantry-removed": "Removed from the pantry.",
}


def notice_text(code: str) -> str:
    """Only fixed messages can be shown from the address bar, never text from the link itself."""
    return NOTICES.get(code, "")


# --- Plan ---


def plan_page(week: WeekPlan, recipes: list[Recipe], today: date, token: str, notice: str = "", error: str = "") -> str:
    days = "".join(_day_card(day.day, day.meals, recipes, week.start, today, token) for day in week.days)
    body = (
        f'<h1>Meals for {e(week.label)}</h1>{_week_nav("/plan", week.previous, week.next)}'
        + ("" if recipes else '<p class="card">No recipes yet. <a href="/recipes/new">Add your first recipe</a> to start planning.</p>')
        + f'<div class="week">{days}</div>'
        + (
            f'<p style="margin-top:1rem"><a class="button" href="/shopping?week={week.start.isoformat()}">'
            f"Shopping list for these {week.meal_count} meal{'s' if week.meal_count != 1 else ''} →</a></p>"
            if week.meal_count
            else ""
        )
    )
    return page(f"Plan: {week.label}", body, active="/plan", notice=notice, error=error)


def _day_card(day: date, meals, recipes: list[Recipe], week_start: date, today: date, token: str) -> str:
    items = "".join(
        f'<li><span><a href="/recipes/{meal.recipe.id}?servings={meal.servings}">{e(meal.recipe.name)}</a>'
        f' <span class="muted small nowrap">for {meal.servings}</span></span>'
        + post_button(
            f"/plan/{meal.id}/delete", "remove", token, {"week": week_start.isoformat()},
            spoken=f"Remove {meal.recipe.name} (for {meal.servings}) from {day:%A}",
        )
        + "</li>"
        for meal in meals
    )
    add_form = ""
    if recipes:
        options = "".join(f'<option value="{recipe.id}">{e(recipe.name)} (serves {recipe.servings})</option>' for recipe in recipes)
        add_form = (
            f'<form method="post" action="/plan" class="add-meal">{csrf_field(token)}'
            f'<input type="hidden" name="day" value="{day.isoformat()}">'
            f'<label class="hint" for="r-{day}">Add a recipe</label>'
            f'<select id="r-{day}" name="recipe_id" required><option value="">Choose a recipe…</option>{options}</select>'
            '<div class="row">'
            f'<input id="s-{day}" type="number" name="servings" min="1" max="100" placeholder="servings" aria-label="Servings (blank: the recipe\'s own)">'
            f'<button class="secondary shrink" aria-label="Add to {day:%A}">Add</button></div></form>'
        )
    badge = '<span class="badge">today</span>' if day == today else ""
    empty = '<p class="muted small">Nothing planned.</p>' if not meals else ""
    return (
        f'<section class="card day{" today" if day == today else ""}" id="day-{day.isoformat()}" aria-label="{day:%A}">'
        f"<h2><span>{day:%a} {day:%b} {day.day}</span>{badge}</h2>"
        f'{empty}<ul class="meals">{items}</ul>{add_form}</section>'
    )


def _week_nav(base: str, previous: date, next_: date) -> str:
    return (
        '<div class="toolbar">'
        f'<a href="{base}?week={previous.isoformat()}">← Previous week</a>'
        f'<a href="{base}?week={next_.isoformat()}">Next week →</a>'
        f'<a href="{base}">This week</a></div>'
    )


# --- Recipes ---


def recipes_page(recipes: list[Recipe], search: str, notice: str = "") -> str:
    search_form = (
        '<form method="get" action="/recipes" class="row" role="search">'
        f'<div><label class="hint" for="q">Search by name</label><input id="q" type="search" name="q" value="{e(search)}"></div>'
        '<div class="shrink"><button class="secondary">Search</button></div></form>'
    )
    if recipes:
        items = "".join(_recipe_item(recipe) for recipe in recipes)
        listing = f'<ul class="plain">{items}</ul>'
    elif search:
        listing = f'<p class="muted">No recipe names contain “{e(search)}”. <a href="/recipes">Show all</a></p>'
    else:
        listing = '<p class="muted">No recipes yet. Add one, or paste one from a website.</p>'
    body = (
        '<div class="toolbar"><h1 style="margin:0">Recipes</h1><span class="spacer"></span>'
        '<a class="button" href="/recipes/new">New recipe</a></div>'
        f'<div class="card stack">{search_form}{listing}</div>'
    )
    return page("Recipes", body, active="/recipes", notice=notice)


def _recipe_item(recipe: Recipe) -> str:
    count = len(recipe.ingredients)  # headings like 'For the sauce:' don't count
    return (
        f'<li><a href="/recipes/{recipe.id}"><strong>{e(recipe.name)}</strong></a>'
        f' <span class="muted small">serves {recipe.servings} · {count} ingredient{"s" if count != 1 else ""}</span></li>'
    )


def recipe_page(
    scaled: ScaledRecipe, times_planned: int, today: date, token: str, notice: str = "", error: str = ""
) -> str:
    recipe = scaled.recipe
    source = _source_html(recipe.source)
    meta = f"Serves {recipe.servings}" + (f" · from {source}" if source else "")
    if times_planned:
        meta += f" · planned {times_planned} time{'s' if times_planned != 1 else ''}"
    scaled_note = (
        f'<p class="notice">Scaled from {recipe.servings} to {scaled.servings} servings. '
        f'<a href="/recipes/{recipe.id}">Show the original</a></p>'
        if scaled.is_scaled
        else ""
    )
    share_query = f"?servings={scaled.servings}" if scaled.is_scaled else ""
    lines = "".join(
        f'<li class="group">{e(line)}</li>' if is_heading(line) else f"<li>{e(line)}</li>" for line in scaled.lines
    ) or '<li class="muted">No ingredients yet.</li>'
    understood = "".join(
        f"<tr><td>{e(format_amount(i.amount)) if i.amount is not None else '—'}</td>"
        f"<td>{e(i.unit.key) if i.unit else '—'}</td><td>{e(i.name)}</td><td>{e(i.note)}</td></tr>"
        for i in recipe.ingredients
    )
    body = (
        f'<div class="toolbar"><h1 style="margin:0">{e(recipe.name)}</h1><span class="spacer"></span>'
        f'<a class="button secondary" href="/recipes/{recipe.id}/text{share_query}">Share as text</a>'
        f'<a class="button secondary" href="/recipes/{recipe.id}/edit">Edit</a>'
        f'<a class="button secondary" href="/recipes/{recipe.id}/delete">Delete</a></div>'
        f'<p class="muted">{meta}</p>{scaled_note}'
        '<div class="grid2"><section class="card stack"><h2>Ingredients</h2>'
        f'<form method="get" action="/recipes/{recipe.id}" class="row">'
        f'<div class="shrink" style="width:7rem"><label class="hint" for="servings">Make it for</label>'
        f'<input id="servings" type="number" name="servings" min="1" max="100" value="{scaled.servings}"></div>'
        '<div class="shrink"><button class="secondary">Scale</button></div></form>'
        f"<ul>{lines}</ul>"
        '<details><summary>How these ingredients were read</summary>'
        f"<table><tr><th>Amount</th><th>Unit</th><th>Ingredient</th><th>Note</th></tr>{understood}</table>"
        '<p class="hint">The shopping list adds up ingredients by these names and units.</p></details></section>'
        f'<section class="card stack"><h2>Plan it</h2>'
        f'<form method="post" action="/plan" class="row">{csrf_field(token)}'
        f'<input type="hidden" name="recipe_id" value="{recipe.id}">'
        f'<div><label class="hint" for="day">Day</label><input id="day" type="date" name="day" value="{today.isoformat()}" required></div>'
        f'<div class="shrink" style="width:6rem"><label class="hint" for="plan-servings">Servings</label>'
        f'<input id="plan-servings" type="number" name="servings" min="1" max="100" value="{scaled.servings}"></div>'
        '<div class="shrink"><button>Add to plan</button></div></form>'
        "<h2>Steps</h2>"
        + (f'<div class="steps">{e(recipe.steps)}</div>' if recipe.steps else '<p class="muted">No steps written down.</p>')
        + "</section></div>"
    )
    return page(recipe.name, body, active="/recipes", notice=notice, error=error)


def recipe_form_page(form: RecipeForm, token: str, recipe_id: int | None = None, error: str = "", paste: str = "") -> str:
    action = f"/recipes/{recipe_id}" if recipe_id is not None else "/recipes"
    title = "Edit recipe" if recipe_id is not None else "New recipe"
    cancel = f"/recipes/{recipe_id}" if recipe_id is not None else "/recipes"
    paste_box = ""
    if recipe_id is None:
        paste_box = (
            '<section class="card stack"><h2>Paste a recipe</h2>'
            '<p class="muted small">Copy a recipe from a website or your notes and paste it here. '
            "It fills in the recipe form for you to check before saving.</p>"
            f'<form method="post" action="/recipes/paste" class="stack">{csrf_field(token)}'
            f'<textarea name="text" rows="14" aria-label="Recipe text" placeholder="Pancakes&#10;Serves 4&#10;&#10;Ingredients&#10;1 1/2 cups flour&#10;2 eggs&#10;&#10;Instructions&#10;Mix and cook.">{e(paste)}</textarea>'
            '<button class="secondary">Fill in the form</button></form></section>'
        )
    body = (
        f"<h1>{title}</h1>"
        f'<div class="grid2">{paste_box}'
        f'<section class="card"><form method="post" action="{action}">{csrf_field(token)}'
        f'<div class="field"><label for="name">Name</label><input id="name" type="text" name="name" value="{e(form.name)}" required maxlength="100"></div>'
        f'<div class="field"><label for="servings">Serves</label><input id="servings" type="number" name="servings" value="{e(form.servings)}" min="1" max="100" required></div>'
        '<div class="field"><label for="ingredients">Ingredients <span class="hint">one per line, like “2 cups flour” or “salt to taste”</span></label>'
        f'<textarea id="ingredients" name="ingredients" rows="10">{e(form.ingredients)}</textarea></div>'
        f'<div class="field"><label for="steps">Steps</label><textarea id="steps" name="steps" rows="8">{e(form.steps)}</textarea></div>'
        '<div class="field"><label for="source">Source <span class="hint">optional: a book, a website, a roommate</span></label>'
        f'<input id="source" type="text" name="source" value="{e(form.source)}" maxlength="500"></div>'
        f'<div class="field row"><div class="shrink"><button>Save recipe</button></div>'
        f'<div class="shrink"><a href="{cancel}">Cancel</a></div></div>'
        "</form></section></div>"
    )
    return page(title, body, active="/recipes", error=error)


def delete_page(recipe: Recipe, times_planned: int, token: str) -> str:
    warning = (
        f" It's on the plan {times_planned} time{'s' if times_planned != 1 else ''}; those meals are removed too."
        if times_planned
        else ""
    )
    body = (
        f'<h1>Delete “{e(recipe.name)}”?</h1><div class="card stack"><p>This can\'t be undone.{warning}</p>'
        f'<div class="row"><div class="shrink">{post_button(f"/recipes/{recipe.id}/delete", "Delete recipe", token, css="danger")}</div>'
        f'<div class="shrink"><a href="/recipes/{recipe.id}">Keep it</a></div></div></div>'
    )
    return page(f"Delete {recipe.name}", body, active="/recipes")


# --- Shopping ---


def shopping_page(report: ShoppingReport, today: date) -> str:
    nav = _week_nav("/shopping", report.start - timedelta(weeks=1), report.start + timedelta(weeks=1))
    heading = f"<h1>Shopping for {e(report.label)}</h1>{nav}"
    if report.meal_count == 0:
        body = heading + (
            f'<p class="card">Nothing is planned this week. <a href="/plan?week={report.start.isoformat()}">'
            "Plan some meals</a> and their ingredients show up here, added together.</p>"
        )
        return page(f"Shopping: {report.label}", body, active="/shopping")

    shopping = report.shopping
    to_buy = "".join(_check_item(line) for line in shopping.to_buy) or '<li class="muted">Everything is in your pantry.</li>'
    have = "".join(
        f'<li>{e(line.name)} <span class="muted small">{e(line.amount_text)}</span></li>' for line in shopping.have
    )
    commands = "\n".join(report.bot_commands)
    body = heading + (
        f'<p class="muted">From {report.meal_count} planned meal{"s" if report.meal_count != 1 else ""}. '
        "Amounts are added up across recipes and rounded up to what you can buy.</p>"
        '<div class="grid2">'
        f'<section class="card"><h2>To buy ({len(shopping.to_buy)})</h2><ul class="plain checklist">{to_buy}</ul>'
        '<p class="hint">Ticking items only crosses them out on this screen; nothing is saved.</p></section>'
        '<div class="stack">'
        + (
            f'<section class="card"><h2>You probably have</h2><ul class="plain">{have}</ul>'
            '<p class="hint"><a href="/pantry">Edit your pantry</a></p></section>'
            if shopping.have
            else ""
        )
        + (
            '<section class="card stack"><h2>Send to the grocery bot</h2>'
            '<p class="small muted">Copy a line and paste it into Discord. Each <code>/add</code> holds up to 20 items.</p>'
            f'<textarea class="code" readonly rows="{max(2, len(report.bot_commands) * 3)}" aria-label="Commands for the grocery bot">{e(commands)}</textarea>'
            "<h2>Plain list</h2>"
            f'<textarea class="code" readonly rows="6" aria-label="Plain shopping list">{e(report.checklist)}</textarea></section>'
            if shopping.to_buy
            else ""
        )
        + "</div></div>"
    )
    return page(f"Shopping: {report.label}", body, active="/shopping")


def _check_item(line) -> str:
    amount = f" — {e(line.amount_text)}" if line.amount_text else ""
    used_in = ", ".join(line.recipes)
    return (
        f"<li><label><input type=\"checkbox\"><span><strong>{e(line.name)}</strong>{amount}"
        f' <span class="muted small">for {e(used_in)}</span></span></label></li>'
    )


# --- Pantry ---


def pantry_page(items: list[str], token: str, notice: str = "", error: str = "", typed: str = "") -> str:
    rows = "".join(
        f'<li class="row"><span>{e(item)}</span><span class="shrink">{post_button("/pantry/delete", "remove", token, {"name": item}, spoken=f"Remove {item}")}</span></li>'
        for item in items
    ) or '<li class="muted">Nothing yet.</li>'
    body = (
        "<h1>Pantry</h1>"
        '<p class="muted">Things you always have. They stay on the shopping list, but under “You probably have”.</p>'
        '<div class="grid2"><section class="card">'
        f'<form method="post" action="/pantry" class="row">{csrf_field(token)}'
        f'<div><label for="pantry-name">Add something</label><input id="pantry-name" type="text" name="name" value="{e(typed)}" placeholder="olive oil" maxlength="60" required></div>'
        '<div class="shrink"><button>Add</button></div></form></section>'
        f'<section class="card"><ul class="plain">{rows}</ul></section></div>'
    )
    return page("Pantry", body, active="/pantry", notice=notice, error=error)


# --- Errors ---


def error_page(status: int, message: str) -> str:
    titles = {400: "That didn't work", 403: "Not allowed", 404: "Not found", 405: "Not allowed", 413: "Too big", 500: "Something went wrong"}
    body = f'<h1>{e(titles.get(status, "Error"))}</h1><div class="card stack"><p>{e(message)}</p><p><a href="/plan">Go to the plan</a></p></div>'
    return page(titles.get(status, "Error"), body)


def _source_html(source: str) -> str:
    """Only real web addresses become links (never javascript: or other schemes)."""
    if source.startswith(("https://", "http://")) and " " not in source:
        return f'<a href="{e(source)}" rel="noopener noreferrer">{e(source)}</a>'
    return e(source)
