"""The page frame, styles, and small HTML helpers shared by every page.

Every value that came from a person goes through e() (HTML escaping), so a
recipe called <script> is shown as text, never run. There's no JavaScript.
"""

from html import escape
from urllib.parse import quote

# A tab icon drawn from an emoji, inside the page itself (no extra request).
FAVICON = "data:image/svg+xml," + quote(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🥕</text></svg>"
)

NAV = [("/plan", "Plan"), ("/recipes", "Recipes"), ("/shopping", "Shopping"), ("/pantry", "Pantry")]

STYLE = """
:root { color-scheme: light dark;
  --bg: #f6f6f3; --card: #ffffff; --text: #1c1c1a; --muted: #5f5f59; --line: #e2e2dc;
  --accent: #2c7a4b; --accent-text: #ffffff; --error: #a8231b; --error-bg: #fcebea; --notice-bg: #e6f2ea; }
@media (prefers-color-scheme: dark) { :root {
  --bg: #151514; --card: #1f1f1d; --text: #ececea; --muted: #a6a69f; --line: #33332f;
  --accent: #62bd85; --accent-text: #0b1a11; --error: #f4b6b1; --error-bg: #3a1c1a; --notice-bg: #1b3124; } }
* { box-sizing: border-box; }
body { margin: 0; font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; background: var(--bg); color: var(--text); }
header.top { display: flex; flex-wrap: wrap; gap: .5rem 1.5rem; align-items: center; padding: .7rem 1.25rem;
  background: var(--card); border-bottom: 1px solid var(--line); }
.brand { font-weight: 700; color: var(--text); text-decoration: none; }
nav { display: flex; flex-wrap: wrap; gap: .25rem; }
nav a { padding: .3rem .75rem; border-radius: 999px; color: var(--text); text-decoration: none; }
nav a:hover { background: var(--bg); }
nav a[aria-current="page"] { background: var(--accent); color: var(--accent-text); }
main { max-width: 1060px; margin: 0 auto; padding: 1.25rem; }
footer { max-width: 1060px; margin: 0 auto; padding: 0 1.25rem 2rem; color: var(--muted); font-size: .85rem; }
h1 { font-size: 1.6rem; line-height: 1.2; margin: .25rem 0 1rem; }
h2 { font-size: 1.1rem; margin: 0 0 .5rem; }
a { color: var(--accent); }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 1rem 1.1rem; }
.stack > * + * { margin-top: 1rem; }
.muted { color: var(--muted); }
.small { font-size: .875rem; }
.notice, .error { padding: .6rem .9rem; border-radius: 10px; margin: 0 0 1rem; }
.notice { background: var(--notice-bg); }
.error { background: var(--error-bg); color: var(--error); font-weight: 600; }
.toolbar { display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: center; margin-bottom: 1rem; }
.toolbar .spacer { flex: 1; }
.week { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: .75rem; }
.day.today { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.day h2 { display: flex; justify-content: space-between; align-items: baseline; }
.badge { font-size: .75rem; font-weight: 600; padding: .05rem .5rem; border-radius: 999px; background: var(--accent); color: var(--accent-text); }
ul.meals { list-style: none; padding: 0; margin: 0 0 .6rem; }
ul.meals li { display: flex; justify-content: space-between; align-items: baseline; gap: .5rem; padding: .3rem 0; border-bottom: 1px dashed var(--line); }
form { margin: 0; }
label { display: block; font-weight: 600; margin-bottom: .25rem; }
.hint { font-weight: 400; color: var(--muted); font-size: .875rem; }
input[type=text], input[type=number], input[type=date], input[type=search], select, textarea {
  width: 100%; font: inherit; padding: .45rem .6rem; border: 1px solid var(--line); border-radius: 8px;
  background: var(--bg); color: var(--text); }
textarea { min-height: 9rem; resize: vertical; }
textarea.code { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: .875rem; min-height: 4rem; }
.field + .field { margin-top: .85rem; }
button, .button { font: inherit; padding: .45rem .95rem; border-radius: 8px; border: 1px solid var(--accent);
  background: var(--accent); color: var(--accent-text); cursor: pointer; text-decoration: none; display: inline-block; }
button.secondary, .button.secondary { background: transparent; color: var(--accent); }
button.link { background: none; border: none; color: var(--muted); padding: 0 .15rem; text-decoration: underline; font-size: .875rem; }
button.danger { background: var(--error); border-color: var(--error); color: var(--card); }
.row { display: flex; gap: .5rem; align-items: flex-end; flex-wrap: wrap; }
.row > * { flex: 1 1 7rem; }
.row > .shrink { flex: 0 0 auto; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 1rem; align-items: start; }
table { border-collapse: collapse; width: 100%; font-size: .9rem; }
th, td { text-align: left; padding: .3rem .5rem; border-bottom: 1px solid var(--line); vertical-align: top; }
ul.plain { list-style: none; padding: 0; margin: 0; }
li.group { list-style: none; font-weight: 600; margin-top: .6rem; }
li.group:first-child { margin-top: 0; }
ul.plain > li { padding: .45rem 0; border-bottom: 1px solid var(--line); }
ul.plain > li:last-child { border-bottom: none; }
.checklist label { font-weight: 400; display: flex; gap: .6rem; align-items: baseline; margin: 0; cursor: pointer; }
.checklist input { flex: none; }
.checklist input:checked + span { text-decoration: line-through; color: var(--muted); }
.steps { white-space: pre-wrap; }
.nowrap { white-space: nowrap; }
form.add-meal { display: grid; gap: .4rem; }
form.add-meal select { min-width: 0; }
details summary { cursor: pointer; color: var(--muted); }
:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
@media print {
  header.top, footer, .toolbar, form, textarea, .hint, details, button, .notice { display: none !important; }
  body { background: #fff; color: #000; }
  main { padding: 0; }
  .card { border: none; padding: 0; box-shadow: none; }
  .grid2, .week { display: block; }
  .card + .card, .day { margin-top: 1rem; }
  a { color: inherit; text-decoration: none; }
}
"""


def e(value: object) -> str:
    """Escape anything for HTML (text and attribute values)."""
    return escape(str(value), quote=True)


def page(title: str, body: str, active: str = "", notice: str = "", error: str = "") -> str:
    nav = "".join(
        f'<a href="{href}"{" aria-current=page" if href == active else ""}>{label}</a>' for href, label in NAV
    )
    messages = (f'<p class="notice" role="status">{e(notice)}</p>' if notice else "") + (
        f'<p class="error" role="alert">{e(error)}</p>' if error else ""
    )
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        f'<title>{e(title)} · Meal planner</title><link rel="icon" href="{FAVICON}"><style>{STYLE}</style></head><body>'
        f'<header class="top"><a class="brand" href="/plan">🥕 Meal planner</a><nav aria-label="Main">{nav}</nav></header>'
        f"<main>{messages}{body}</main>"
        "<footer>Runs on your computer. Your recipes are saved in a file next to the app.</footer>"
        "</body></html>"
    )


def csrf_field(token: str) -> str:
    """A hidden form field proving the form came from this app (see web/app.py)."""
    return f'<input type="hidden" name="csrf" value="{e(token)}">'


def post_button(
    action: str, label: str, token: str, hidden: dict[str, str] | None = None, css: str = "link", spoken: str = ""
) -> str:
    """A one-button form, for actions that change data (they must be POST, never a plain link).

    `spoken` is the full name a screen reader says, when the short label needs
    context: a list of "remove" buttons becomes "Remove salt", "Remove water".
    It should start with the label, so voice control ("click remove") works.
    """
    fields = "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in (hidden or {}).items())
    name = f' aria-label="{e(spoken)}"' if spoken else ""
    return (
        f'<form method="post" action="{e(action)}">{csrf_field(token)}{fields}'
        f'<button class="{e(css)}"{name}>{e(label)}</button></form>'
    )
