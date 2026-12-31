"""Tests for tools/try_bot.py, the terminal playground."""

import pytest

from tools.try_bot import InputError, build, handle


@pytest.fixture
def playground(tmp_path):
    return build(tmp_path / "play.db", downloads=tmp_path)


def test_text_after_the_command_fills_the_first_option(playground):
    parsed = playground.parse("/add milk, eggs split:me")
    assert (parsed.name, parsed.options) == ("add", {"item": "milk, eggs", "split": "me"})


def test_named_options_and_subcommands(playground):
    parsed = playground.parse("/reminders on day:Sunday hour:18 timezone:America/New_York")
    assert parsed.name == "reminders on"
    assert parsed.options == {"day": "sunday", "hour": 18, "timezone": "America/New_York"}


def test_option_values_can_contain_spaces_and_colons(playground):
    parsed = playground.parse("/split chips who:Sam, Alex")
    assert parsed.options == {"item": "chips", "who": "Sam, Alex"}
    assert playground.parse("/add note: buy 2").options == {"item": "note: buy 2"}


@pytest.mark.parametrize(
    "line, message",
    [
        ("/nope", "no /nope command"),
        ("/price milk", "needs amount:"),
        ("/reminders", "needs one of"),
        ("/reminders on day:funday hour:1", "must be one of"),
        ("/reminders on day:sunday hour:24", "between 0 and 23"),
        ("/reminders on day:sunday hour:six", "whole number"),
        ("/ping loudly", "doesn't take any options"),
    ],
)
def test_bad_lines_explain_themselves(playground, line, message):
    with pytest.raises(InputError, match=message):
        playground.parse(line)


def test_a_session_with_two_people(playground):
    assert "Welcome, Jackson" in handle(playground, "/join")
    assert "now Sam" in handle(playground, ":as Sam")
    handle(playground, "/join")
    handle(playground, "/add milk price:4")
    assert "Jackson owes Sam $2.00" in handle(playground, "/paid")
    assert "(only you can see this)" in handle(playground, "/reminders status")


def test_weekly_check_in_via_tick(playground):
    handle(playground, "/join")
    handle(playground, "/reminders on day:sunday hour:18")
    posted = handle(playground, ":tick 2099-01-04T18:01:00+00:00")  # a Sunday, long after now
    assert "#general" in posted
    assert "No weekly check-ins" in handle(playground, ":tick 2099-01-04T18:06:00+00:00")


def test_export_file_is_saved(playground, tmp_path):
    handle(playground, "/join")
    handle(playground, "/add milk price:4")
    handle(playground, "/paid")
    text = handle(playground, "/export")
    assert (tmp_path / "grocery-trips.csv").read_text().startswith("date,")
    assert "saved the attached file" in text


def test_quit_and_blank_lines(playground):
    assert handle(playground, "   ") == ""
    assert handle(playground, ":quit") is None
