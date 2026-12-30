"""Building the dashboard's HTML. Every value from the database goes through e()
(html.escape): names and items are typed by roommates, so they're never trusted."""

from html import escape

from core.balances import outstanding_cents, totals_for
from core.money import format_cents

from dashboard.charts import bar_list, column_chart
from dashboard.data import GroupData, GroupInfo


def e(value: object) -> str:
    return escape(str(value), quote=True)


STYLE = """
.viz-root {
  color-scheme: light;
  --surface-0: #f6f6f4; --surface-1: #ffffff; --border: #e4e4e0;
  --text-primary: #191919; --text-secondary: #666666;
  --series-1: #257de0; --grid: #e9e9e6;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --surface-0: #111111; --surface-1: #191919; --border: #2c2c2c;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --series-1: #338ced; --grid: #2a2a2a;
  }
}
:root[data-theme="dark"] .viz-root {
  color-scheme: dark;
  --surface-0: #111111; --surface-1: #191919; --border: #2c2c2c;
  --text-primary: #efefef; --text-secondary: #9c9c9c;
  --series-1: #338ced; --grid: #2a2a2a;
}
* { box-sizing: border-box; }
body { margin: 0; font: 15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
.viz-root { background: var(--surface-0); color: var(--text-primary); min-height: 100vh; padding: 24px; }
main { max-width: 980px; margin: 0 auto; display: grid; gap: 20px; }
header { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px; }
h1 { font-size: 22px; margin: 0; } h2 { font-size: 16px; margin: 0 0 12px; }
.muted, .axis-note { color: var(--text-secondary); }
.card { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.kpi .label { color: var(--text-secondary); font-size: 13px; }
.kpi .value { font-size: 32px; font-weight: 600; font-variant-numeric: tabular-nums; }
.kpi .note { color: var(--text-secondary); font-size: 13px; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 20px; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }
th { color: var(--text-secondary); font-weight: 500; font-size: 13px; }
td.num, th.num { text-align: right; }
.chart { max-width: 100%; height: auto; display: block; }  /* never scaled up: bars stay <= 24px */
.chart .grid { stroke: var(--grid); stroke-width: 1; }
.chart .axis { fill: var(--text-secondary); font-size: 11px; }
.chart .bar { fill: var(--series-1); }
.chart .hit { fill: transparent; }
.chart .mark:hover .bar { opacity: 0.8; }
.bar-list { display: grid; gap: 8px; }
.bar-row { display: grid; grid-template-columns: minmax(80px, 140px) 1fr auto; gap: 10px; align-items: center; }
.bar-track { height: 12px; }
.bar-fill { display: block; height: 12px; background: var(--series-1); border-radius: 0 4px 4px 0; min-width: 2px; }
.bar-value { font-variant-numeric: tabular-nums; }
details { margin-top: 10px; } summary { cursor: pointer; color: var(--text-secondary); font-size: 13px; }
ul.plain { list-style: none; padding: 0; margin: 0; display: grid; gap: 6px; }
a { color: var(--series-1); }
.empty { padding: 12px 0; color: var(--text-secondary); }
"""


THEMES = ("light", "dark")


def page(title: str, body: str, theme: str | None = None) -> str:
    """A full HTML page. theme 'light'/'dark' forces one; None follows the computer."""
    theme_attr = f" data-theme='{theme}'" if theme in THEMES else ""
    return (
        f"<!DOCTYPE html><html lang='en'{theme_attr}><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{e(title)}</title><style>{STYLE}</style></head>"
        f"<body><div class='viz-root'><main>{body}</main></div></body></html>"
    )


def money(cents: int) -> str:
    return format_cents(cents)


def _name(people: dict, person_id: int) -> str:
    person = people.get(person_id)
    return person.display_name if person else "someone"


def describe_split(item, people: dict) -> str:
    """'everyone', 'Sam only', or 'Sam, Alex' (people = current members)."""
    names = [people[p].display_name for p in item.split_among if p in people]
    if set(item.split_among) == set(people) and len(names) > 1:
        return "everyone"
    if len(names) == 1:
        return f"{names[0]} only"
    return ", ".join(names)


# --- Pages ---


def group_picker(groups: list[GroupInfo]) -> str:
    links = "".join(
        f"<li><a href='/group/{group.id}'>Discord server {e(group.server_id)}</a></li>" for group in groups
    )
    return page(
        "Grocery dashboard",
        "<header><h1>🛒 Grocery dashboard</h1></header>"
        f"<section class='card'><h2>Pick a server</h2><ul class='plain'>{links}</ul></section>",
    )


def empty_page() -> str:
    return page(
        "Grocery dashboard",
        "<header><h1>🛒 Grocery dashboard</h1></header>"
        "<section class='card'><p class='empty'>No groups yet. Run <code>/join</code> in Discord first.</p></section>",
    )


def error_page(message: str) -> str:
    return page(
        "Grocery dashboard: problem",
        f"<header><h1>🛒 Grocery dashboard</h1></header><section class='card'><h2>Can't show the dashboard</h2>"
        f"<p>{e(message)}</p></section>",
    )


def group_page(data: GroupData, generated_at: str, theme: str | None = None) -> str:
    here = f"/group/{data.info.id}"
    body = [
        "<header><h1>🛒 Grocery dashboard</h1>"
        f"<span class='muted'>Discord server {e(data.info.server_id)} · updated {e(generated_at)} UTC · "
        f"<a href='{here}{'?theme=' + theme if theme in THEMES else ''}'>refresh</a> · theme: "
        f"<a href='{here}?theme=light'>light</a> / <a href='{here}?theme=dark'>dark</a> / "
        f"<a href='{here}'>auto</a></span></header>",
        _kpis(data),
        _reminder(data),
        "<div class='grid2'>",
        _shopping_list(data),
        _balances(data),
        "</div>",
        _weekly(data),
        "<div class='grid2'>",
        _shares(data),
        _top_items(data),
        "</div>",
        _recent_trips(data),
        "<p class='muted'>Read-only: this page never changes the bot's data. "
        "Make changes with the bot's commands in Discord.</p>",
    ]
    return page("Grocery dashboard", "".join(body), theme)


# --- Sections ---


def _kpis(data: GroupData) -> str:
    month = data.month.stats
    shopping = data.shopping
    owed_total = sum(balance.amount_cents for balance in data.balances.balances)
    missing = len(shopping.unpriced)
    tiles = [
        ("Spent this month", money(month.total_cents),
         f"{month.trip_count} trip{'s' if month.trip_count != 1 else ''} since {data.month.since:%B} 1"),
        ("On the list", f"{len(shopping.items)} item{'s' if len(shopping.items) != 1 else ''}",
         f"{money(shopping.total_cents)} priced so far" + (f" · {missing} need a price" if missing else "")),
        ("Owed between roommates", money(owed_total),
         f"{len(data.balances.balances)} unsettled pair{'s' if len(data.balances.balances) != 1 else ''}"),
    ]
    cells = "".join(
        f"<div class='card kpi'><div class='label'>{e(label)}</div><div class='value'>{e(value)}</div>"
        f"<div class='note'>{e(note)}</div></div>"
        for label, value, note in tiles
    )
    return f"<section class='kpis'>{cells}</section>"


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def reminder_text(reminder) -> str:
    if reminder is None:
        return "Weekly check-in: off (turn it on in Discord with /reminders on)"
    schedule = reminder.schedule
    hour = f"{schedule.hour % 12 or 12}{'am' if schedule.hour < 12 else 'pm'}"
    return f"Weekly check-in: {WEEKDAYS[schedule.weekday]}s at {hour} ({schedule.timezone})"


def _reminder(data: GroupData) -> str:
    return f"<p class='muted'>🔔 {e(reminder_text(data.reminder))}</p>"


def _shopping_list(data: GroupData) -> str:
    shopping = data.shopping
    if not shopping.items:
        return "<section class='card'><h2>Shopping list</h2><p class='empty'>The list is empty.</p></section>"
    rows = []
    for item in shopping.items:
        if item.price_cents is not None:
            price = money(item.price_cents)
        else:
            last = shopping.last_price(item)
            price = f"<span class='muted'>no price{e(f' (last {money(last)})') if last else ''}</span>"
        rows.append(
            f"<tr><td class='muted'>#{e(item.id)}</td><td>{e(item.name)}</td>"
            f"<td class='num'>{price}</td><td>{e(describe_split(item, shopping.people))}</td></tr>"
        )
    return (
        "<section class='card'><h2>Shopping list</h2><table><thead><tr><th>#</th><th>Item</th>"
        "<th class='num'>Price</th><th>Split</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></section>"
    )


def _balances(data: GroupData) -> str:
    report = data.balances
    if not report.balances:
        return "<section class='card'><h2>Who owes whom</h2><p class='empty'>Everyone's square ✅</p></section>"
    lines = "".join(
        f"<li>{e(_name(report.people, b.debtor_id))} owes {e(_name(report.people, b.creditor_id))} "
        f"<strong>{e(money(b.amount_cents))}</strong></li>"
        for b in report.balances
    )
    people_rows = []
    for person_id, person in data.shopping.people.items():
        totals = totals_for(report.balances, person_id)
        net = totals.owed_cents - totals.owes_cents
        label = "is owed" if net > 0 else "owes" if net < 0 else "is square"
        amount = f" {money(abs(net))}" if net else ""
        people_rows.append(f"<tr><td>{e(person.display_name)}</td><td>{e(label + amount)}</td></tr>")
    return (
        f"<section class='card'><h2>Who owes whom</h2><ul class='plain'>{lines}</ul>"
        "<details><summary>Each person's overall position</summary><table><tbody>"
        + "".join(people_rows) + "</tbody></table></details></section>"
    )


def _weekly(data: GroupData) -> str:
    points = [(f"{monday:%b} {monday.day}", cents, f"Week of {monday:%b} {monday.day}") for monday, cents in data.weekly]
    chart = column_chart(points, money, title="Spending per week, last 12 weeks")
    table_rows = "".join(
        f"<tr><td>Week of {e(f'{monday:%b} {monday.day}, {monday.year}')}</td><td class='num'>{e(money(cents))}</td></tr>"
        for monday, cents in data.weekly
    )
    return (
        "<section class='card'><h2>Spending per week</h2>"
        f"<p class='axis-note'>Last 12 weeks (weeks start Monday, UTC). Hover a column for its total.</p>{chart}"
        "<details><summary>Show as a table</summary><table><thead><tr><th>Week</th><th class='num'>Spent</th>"
        f"</tr></thead><tbody>{table_rows}</tbody></table></details></section>"
    )


def _shares(data: GroupData) -> str:
    stats = data.month.stats
    rows = [(_name(data.people_ever, person_id), cents) for person_id, cents in stats.shares.items()]
    return (
        f"<section class='card'><h2>Each person's share this month</h2>{bar_list(rows, money)}"
        "<p class='muted'>What each person's items cost, whoever paid at the store.</p></section>"
    )


def _top_items(data: GroupData) -> str:
    rows = data.all_time.stats.top_items
    return f"<section class='card'><h2>Top items (all time)</h2>{bar_list(rows, money)}</section>"


def _recent_trips(data: GroupData) -> str:
    if not data.recent_trips:
        return "<section class='card'><h2>Recent trips</h2><p class='empty'>No trips yet.</p></section>"
    rows = []
    for report in data.recent_trips:
        trip = report.trip
        unpaid = outstanding_cents(trip.debts)
        status = "nobody owed anything" if not trip.debts else ("all paid back ✅" if unpaid == 0 else f"{money(unpaid)} still owed")
        items = ", ".join(item.name for item in trip.items)
        rows.append(
            f"<tr><td>{e(trip.created_at[:10])}</td><td>{e(_name(report.people, trip.paid_by))}</td>"
            f"<td class='num'>{e(money(trip.total_cents))}</td><td>{e(items)}</td><td>{e(status)}</td></tr>"
        )
    return (
        "<section class='card'><h2>Recent trips</h2><table><thead><tr><th>Date</th><th>Paid by</th>"
        "<th class='num'>Total</th><th>Items</th><th>Status</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table></section>"
    )
