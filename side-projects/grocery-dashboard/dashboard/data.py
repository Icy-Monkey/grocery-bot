"""Loading dashboard data, read-only, through grocery-bot's own services.

grocery-bot must be importable first: call use_grocery_bot() before importing
anything else from this package that touches its code.
"""

import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

WEEKS_SHOWN = 12
RECENT_TRIPS = 10


class DashboardError(Exception):
    """A setup problem the person running the dashboard can fix. Shown as written."""


def use_grocery_bot(bot_dir: str | Path) -> None:
    """Make grocery-bot's packages (core, services, storage) importable."""
    bot_dir = Path(bot_dir).resolve()
    if not (bot_dir / "services" / "grocery.py").exists():
        raise DashboardError(
            f"Can't find grocery-bot at {bot_dir}. Pass its folder with --bot-dir."
        )
    if str(bot_dir) not in sys.path:
        sys.path.insert(0, str(bot_dir))
    from services.grocery import GroceryService

    if not hasattr(GroceryService, "all_trip_reports"):
        raise DashboardError(
            "This grocery-bot checkout is too old for the dashboard. "
            "Check out the next/v1.2 branch (or newer) in grocery-bot."
        )


def open_read_only(db_path: str | Path) -> sqlite3.Connection:
    """Open the database so that any attempt to change it fails."""
    db_path = Path(db_path).resolve()
    if not db_path.exists():
        raise DashboardError(f"No database at {db_path}. Start the bot once, or pass --db.")
    connection = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def check_schema(connection: sqlite3.Connection) -> None:
    """The database and the grocery-bot code must be at the same migration."""
    from storage.database import MIGRATIONS_DIR, schema_version

    latest = max(int(path.name.split("_")[0]) for path in MIGRATIONS_DIR.glob("*.sql"))
    current = schema_version(connection)
    if current < latest:
        raise DashboardError(
            f"The database is at version {current} but grocery-bot expects {latest}. "
            "Start the bot once to upgrade it (it backs up the database first)."
        )
    if current > latest:
        raise DashboardError(
            f"The database is newer (version {current}) than this grocery-bot code ({latest}). "
            "Update the grocery-bot checkout."
        )


@dataclass(frozen=True)
class GroupInfo:
    id: int
    server_id: int


def list_groups(connection: sqlite3.Connection) -> list[GroupInfo]:
    rows = connection.execute("SELECT id, discord_guild_id FROM groups ORDER BY id").fetchall()
    return [GroupInfo(id=row["id"], server_id=row["discord_guild_id"]) for row in rows]


@dataclass(frozen=True)
class GroupData:
    """Everything one dashboard page shows, already computed."""

    info: GroupInfo
    shopping: object  # services.grocery.ShoppingList
    balances: object  # services.grocery.BalanceReport
    month: object  # services.grocery.StatsReport (this month)
    all_time: object  # services.grocery.StatsReport
    recent_trips: tuple  # services.grocery.TripReport, newest first
    weekly: tuple[tuple[date, int], ...]  # (Monday of the week, cents spent), oldest first
    people_ever: dict  # person id -> Person, including people who left
    reminder: object | None = None  # core.reminders.Reminder (grocery-bot v1.3+), if turned on


def load_group(connection: sqlite3.Connection, info: GroupInfo, today: date | None = None) -> GroupData:
    from services.grocery import GroceryService
    from storage.store import Storage

    service = GroceryService(Storage(connection))
    today = today or datetime.now(timezone.utc).date()
    reports = service.all_trip_reports(info.id)
    month = service.stats(info.id, this_month=True, today=today)
    return GroupData(
        info=info,
        shopping=service.shopping_list(info.id),
        balances=service.balances(info.id),
        month=month,
        all_time=service.stats(info.id, this_month=False, today=today),
        recent_trips=tuple(reversed(reports[-RECENT_TRIPS:])),
        weekly=weekly_totals(reports, today),
        people_ever=month.people,
        # Weekly check-ins arrived in grocery-bot v1.3; older versions simply have none.
        reminder=service.reminder(info.id) if hasattr(service, "reminder") else None,
    )


def weekly_totals(reports, today: date, weeks: int = WEEKS_SHOWN) -> tuple[tuple[date, int], ...]:
    """Cents spent per week (Monday-start, UTC) for the last `weeks` weeks, zeros included."""
    this_monday = today - timedelta(days=today.weekday())
    starts = [this_monday - timedelta(weeks=back) for back in range(weeks - 1, -1, -1)]
    totals = {start: 0 for start in starts}
    for report in reports:
        day = date.fromisoformat(report.trip.created_at[:10])
        monday = day - timedelta(days=day.weekday())
        if monday in totals:
            totals[monday] += report.trip.total_cents
    return tuple(totals.items())
