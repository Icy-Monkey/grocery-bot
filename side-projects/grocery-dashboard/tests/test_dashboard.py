"""Tests for loading data, rendering pages, and the web server."""

import json
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest
from conftest import TODAY

from dashboard import render
from dashboard.data import DashboardError, check_schema, list_groups, load_group, open_read_only, weekly_totals
from dashboard.server import serve


@pytest.fixture
def group_data(db_path):
    connection = open_read_only(db_path)
    [group] = list_groups(connection)
    data = load_group(connection, group, today=TODAY)
    yield data
    connection.close()


# --- Data ---


def test_database_is_opened_read_only(db_path):
    connection = open_read_only(db_path)

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        connection.execute("DELETE FROM people")
    connection.close()


def test_missing_database_is_a_friendly_error(tmp_path):
    with pytest.raises(DashboardError, match="No database"):
        open_read_only(tmp_path / "nope.db")


def test_old_database_must_be_upgraded_first(db_path):
    writable = sqlite3.connect(db_path)
    writable.execute("PRAGMA user_version = 1")
    writable.commit()
    writable.close()

    with pytest.raises(DashboardError, match="Start the bot once to upgrade"):
        check_schema(open_read_only(db_path))


def test_group_data_matches_what_the_bot_would_say(group_data):
    assert [item.name for item in group_data.shopping.items] == ["milk", "bread"]
    assert group_data.month.stats.trip_count == 2  # Dec 8 and Dec 15
    assert group_data.month.stats.total_cents == 1800
    assert group_data.all_time.stats.top_items[0] == ("milk", 2200)
    [first, *_] = group_data.recent_trips
    assert first.trip.total_cents == 1200  # newest first


def test_weekly_totals_include_empty_weeks(group_data):
    weekly = dict(group_data.weekly)

    assert len(weekly) == 12
    assert weekly[date(2026, 11, 30)] == 1350
    assert weekly[date(2026, 12, 7)] == 600
    assert weekly[date(2026, 12, 14)] == 1200
    assert weekly[date(2026, 11, 23)] == 0
    assert max(weekly) == date(2026, 12, 14)  # this week (today is Sunday Dec 20)


def test_weekly_totals_with_no_trips():
    assert all(cents == 0 for _, cents in weekly_totals([], TODAY))


# --- Rendering ---


def test_page_shows_the_key_figures(group_data):
    html = render.group_page(group_data, "2026-12-20 12:00")

    assert "Spent this month" in html and "$18.00" in html
    assert "no price (last $12.00)" in html
    assert "Jackson owes Sam" in html
    assert "Spending per week" in html and "<svg" in html
    assert "Show as a table" in html


def test_names_and_items_are_escaped(group_data):
    html = render.group_page(group_data, "now")

    assert "<b>chips</b>" not in html
    assert "&lt;b&gt;chips&lt;/b&gt;" in html


def test_empty_and_error_pages():
    assert "Run <code>/join</code>" in render.empty_page()
    assert "&lt;oops&gt;" in render.error_page("<oops>")


# --- Server ---


@pytest.fixture
def base_url(db_path):
    server = serve(db_path, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url) as response:
            return response.status, response.headers, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode("utf-8")


def test_home_redirects_to_the_only_group(base_url):
    status, headers, body = get(base_url + "/")

    assert status == 200 and "Spending per week" in body  # urllib followed the redirect
    assert "default-src 'none'" in headers["Content-Security-Policy"]


def test_json_summary(base_url):
    status, _, body = get(base_url + "/group/1.json")
    data = json.loads(body)

    assert status == 200
    assert [item["name"] for item in data["list"]] == ["milk", "bread"]
    assert data["balances"]  # Jackson and Alex owe Sam


def test_unknown_pages_and_groups(base_url):
    assert get(base_url + "/group/99")[0] == 404
    assert get(base_url + "/nope")[0] == 404
    assert get(base_url + "/health")[2] == "ok"


def test_missing_database_shows_an_error_page(tmp_path):
    server = serve(tmp_path / "missing.db", "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, body = get(f"http://127.0.0.1:{server.server_port}/")
    finally:
        server.shutdown()
        server.server_close()

    assert status == 500 and "No database" in body


def test_theme_can_be_forced_and_bad_values_are_ignored(group_data):
    assert "<html lang='en' data-theme='light'>" in render.group_page(group_data, "now", "light")
    assert "<html lang='en'>" in render.group_page(group_data, "now", "<script>")


def test_theme_from_the_address(base_url):
    assert "data-theme='dark'" in get(base_url + "/group/1?theme=dark")[2]


def test_demo_database(tmp_path):
    from dashboard.demo import build_demo

    build_demo(tmp_path / "demo.db", TODAY)
    connection = open_read_only(tmp_path / "demo.db")
    [group] = list_groups(connection)
    data = load_group(connection, group, today=TODAY)

    assert data.all_time.stats.trip_count >= 10
    assert sum(cents > 0 for _, cents in data.weekly) >= 10
    assert len(data.shopping.items) == 4


def test_weekly_check_in_is_shown_when_turned_on(db_path):
    from datetime import datetime, timezone

    from services.grocery import GroceryService
    from storage.store import Storage

    page_before = render.group_page(_load(db_path), "now")
    assert "Weekly check-in: off" in page_before

    storage = Storage.open(db_path)  # a writable connection, as the bot would have
    service = GroceryService(storage)
    group = service.group_for_server(list_groups(open_read_only(db_path))[0].server_id)
    service.set_reminder(group, 42, "sunday", 18, "America/New_York", now=datetime.now(timezone.utc))
    storage.close()

    data = _load(db_path)
    assert "Weekly check-in: Sundays at 6pm (America/New_York)" in render.group_page(data, "now")
    from dashboard.server import summary
    assert summary(data)["reminder"] == {"weekday": 6, "hour": 18, "timezone": "America/New_York"}


def _load(db_path):
    connection = open_read_only(db_path)
    return load_group(connection, list_groups(connection)[0], today=TODAY)
