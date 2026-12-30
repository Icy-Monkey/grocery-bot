# grocery-dashboard

A read-only web dashboard for [grocery-bot](../..)'s database: the
shopping list, who owes whom, spending per week, each person's share, top
items, and recent trips, in your browser.

It's a second **adapter** beside the Discord bot: it calls grocery-bot's own
`services/` and `core/` code, so every number matches what the bot says.

## Run it

```bash
cd grocery-dashboard
python3 -m dashboard                 # uses the grocery-bot repo it lives in, and its grocery.db
```

Then open <http://127.0.0.1:8765>. Press `Ctrl+C` to stop.

Options: `--db PATH` (a different database), `--bot-dir PATH` (where
grocery-bot is), `--port 8765`. Theme: add `?theme=light` or `?theme=dark` to
the address, or use the links in the header (default follows your computer).

**Needs:** grocery-bot checked out on `next/v1.2` or newer (the dashboard uses
its stats and export features), and a database the bot has opened at least once
with that version (so it's upgraded). The dashboard tells you if either is off.
With `next/v1.3` or newer it also shows the weekly check-in schedule (`/reminders`).

## Try it with demo data

```bash
python3 -m dashboard.demo /tmp/demo.db      # never overwrites an existing file
python3 -m dashboard --db /tmp/demo.db
```

## Safety

- **Read-only:** the database is opened with SQLite's `mode=ro`, so the
  dashboard can't change anything, even by mistake.
- **Only this computer:** it listens on `127.0.0.1` unless you pass `--host`.
- **No scripts:** every name and item is HTML-escaped, and the page sends a
  `Content-Security-Policy` that forbids scripts entirely.
- **No extra libraries:** only Python's standard library (pytest for tests).

## Layout

| File | Job |
|---|---|
| `dashboard/data.py` | Open the database read-only, check its version, load everything through grocery-bot's services |
| `dashboard/charts.py` | Hand-built SVG column chart and bar list |
| `dashboard/render.py` | The HTML page (all values escaped) |
| `dashboard/server.py` | The web server and its routes (`/`, `/group/<id>`, `/group/<id>.json`, `/health`) |
| `dashboard/demo.py` | Builds a realistic demo database |

## Tests

```bash
python3 -m venv venv && venv/bin/pip install -r requirements-dev.txt
venv/bin/pytest
```

Tests build their own databases with grocery-bot's code (set
`GROCERY_BOT_DIR` to use a different grocery-bot folder).
