"""When is a weekly reminder due? Pure date math, no Discord or storage."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from core.errors import GroceryError

CATCH_UP = timedelta(hours=24)  # if the bot was offline at the time, still post within a day
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@dataclass(frozen=True)
class ReminderSchedule:
    weekday: int  # 0 = Monday
    hour: int  # 0-23, in `timezone`
    timezone: str  # IANA name, e.g. "America/New_York"


@dataclass(frozen=True)
class Reminder:
    """A group's weekly reminder setting."""

    group_id: int
    channel_id: int  # where to post
    schedule: ReminderSchedule
    last_sent: datetime | None  # UTC


@cache
def _official_names() -> dict[str, str]:
    """Every timezone name, keyed by its lowercase form."""
    return {name.casefold(): name for name in available_timezones()}


def parse_timezone(name: str) -> str:
    """Check a timezone name and return its official spelling: 'america/new_york' ->
    'America/New_York'. (Some computers ignore capitals in these names and others
    don't, so only the official spelling is saved.)"""
    official = _official_names().get(name.strip().casefold())
    if official is None:
        raise GroceryError(
            f"'{name}' isn't a timezone I know. Use a name like America/New_York, "
            "Europe/London or UTC."
        )
    return official


def latest_scheduled_time(schedule: ReminderSchedule, now: datetime) -> datetime:
    """The most recent moment (at or before `now`) the reminder was scheduled for, in UTC."""
    zone = ZoneInfo(schedule.timezone)
    local_now = now.astimezone(zone)
    days_back = (local_now.weekday() - schedule.weekday) % 7
    day = local_now.date() - timedelta(days=days_back)
    scheduled = datetime(day.year, day.month, day.day, schedule.hour, tzinfo=zone)
    if scheduled > local_now:  # today is the day, but the hour hasn't come yet
        # Arithmetic on a zoned datetime is wall-clock arithmetic: this stays at the same
        # local hour even across a daylight-saving change, and the UTC offset is recomputed.
        scheduled -= timedelta(days=7)
    return scheduled.astimezone(timezone.utc)


def is_due(schedule: ReminderSchedule, now: datetime, last_sent: datetime | None) -> bool:
    """Due if the latest scheduled time has passed (within the catch-up window)
    and nothing was sent since then."""
    scheduled = latest_scheduled_time(schedule, now)
    if now - scheduled > CATCH_UP:
        return False
    return last_sent is None or last_sent < scheduled
