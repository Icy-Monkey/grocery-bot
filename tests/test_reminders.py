"""Tests for core/reminders.py: when a weekly reminder is due."""

from datetime import datetime, timedelta, timezone

import pytest

from core.errors import GroceryError
from core.reminders import ReminderSchedule, is_due, latest_scheduled_time, parse_timezone

UTC = timezone.utc
SUNDAY_6PM_UTC = ReminderSchedule(weekday=6, hour=18, timezone="UTC")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_latest_scheduled_time():
    # 2026-12-20 is a Sunday.
    assert latest_scheduled_time(SUNDAY_6PM_UTC, at("2026-12-20 18:00")) == at("2026-12-20 18:00")
    assert latest_scheduled_time(SUNDAY_6PM_UTC, at("2026-12-20 17:59")) == at("2026-12-13 18:00")
    assert latest_scheduled_time(SUNDAY_6PM_UTC, at("2026-12-23 09:00")) == at("2026-12-20 18:00")


def test_due_once_after_the_time():
    now = at("2026-12-20 18:03")

    assert is_due(SUNDAY_6PM_UTC, now, last_sent=None)
    assert not is_due(SUNDAY_6PM_UTC, now, last_sent=at("2026-12-20 18:00"))
    assert is_due(SUNDAY_6PM_UTC, now, last_sent=at("2026-12-13 18:01"))  # last week's doesn't count


def test_not_due_before_the_time():
    assert not is_due(SUNDAY_6PM_UTC, at("2026-12-20 17:59"), last_sent=at("2026-12-13 18:00"))


def test_catch_up_within_a_day_but_not_later():
    assert is_due(SUNDAY_6PM_UTC, at("2026-12-21 17:00"), last_sent=None)  # 23h late
    assert not is_due(SUNDAY_6PM_UTC, at("2026-12-21 19:00"), last_sent=None)  # 25h late


def test_timezones_are_respected():
    seattle_sunday_6pm = ReminderSchedule(weekday=6, hour=18, timezone="America/Los_Angeles")

    # 6pm Pacific (winter, UTC-8) is 02:00 UTC on Monday.
    assert latest_scheduled_time(seattle_sunday_6pm, at("2026-12-21 02:30")) == at("2026-12-21 02:00")
    assert not is_due(seattle_sunday_6pm, at("2026-12-20 18:30"), last_sent=at("2026-12-14 02:00"))


def test_daylight_saving_week_keeps_the_local_hour():
    # US clocks spring forward on 2026-03-08. 6pm Pacific becomes UTC-7 = 01:00 UTC Monday.
    seattle = ReminderSchedule(weekday=6, hour=18, timezone="America/Los_Angeles")

    assert latest_scheduled_time(seattle, at("2026-03-09 01:30")) == at("2026-03-09 01:00")


@pytest.mark.parametrize("weekday", range(7))
@pytest.mark.parametrize("hour", [0, 9, 23])
def test_every_hour_of_a_week_is_due_exactly_once(weekday, hour):
    schedule = ReminderSchedule(weekday=weekday, hour=hour, timezone="Europe/London")
    # Turned on at the start: turning on counts as "sent now" (no instant catch-up post).
    # The odd start time (Sunday 12:02) never coincides with a tested schedule, so each
    # schedule falls inside the 7-day window exactly once.
    now, sends = at("2026-12-13 12:02"), 0
    last_sent = now
    for _ in range(7 * 24 * 12):  # every 5 minutes for a week
        if is_due(schedule, now, last_sent):
            sends, last_sent = sends + 1, now
        now += timedelta(minutes=5)
    assert sends == 1


def test_timezone_names():
    assert parse_timezone("America/New_York") == "America/New_York"
    assert parse_timezone(" america/new_york ") == "America/New_York"  # official spelling saved
    assert parse_timezone("utc") == "UTC"
    with pytest.raises(GroceryError):
        parse_timezone("../../etc/passwd")
    with pytest.raises(GroceryError, match="isn't a timezone"):
        parse_timezone("Mars/Olympus")


@pytest.mark.parametrize("zone", ["America/Los_Angeles", "Europe/London"])
@pytest.mark.parametrize("start", ["2026-02-27", "2026-10-17"])  # 5 weeks across each clock change
@pytest.mark.parametrize("hour", [0, 1, 2, 3, 23])  # includes the hours that vanish or repeat
def test_posts_once_per_local_week_across_daylight_saving(zone, start, hour):
    schedule = ReminderSchedule(weekday=6, hour=hour, timezone=zone)  # Sunday: when clocks change
    now = at(f"{start} 00:02")
    last_sent, sent = now, []
    for _ in range(5 * 7 * 24 * 4):  # every 15 minutes
        if is_due(schedule, now, last_sent):
            sent.append(now)
            last_sent = now
        now += timedelta(minutes=15)

    # A local week is 167, 168 or 169 real hours long, depending on the clock change.
    gaps = [(later - earlier) / timedelta(hours=1) for earlier, later in zip(sent, sent[1:])]
    assert len(sent) >= 4
    assert all(166.9 <= gap <= 169.1 for gap in gaps), gaps
