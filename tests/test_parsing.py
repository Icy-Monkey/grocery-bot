"""Tests for bot/parsing.py: turning typed Discord text into service inputs."""

import pytest

from bot.parsing import parse_item_names, parse_person, parse_split
from core.errors import GroceryError
from services.grocery import PersonRef, SplitRequest

ME = 1001


def test_item_names_split_on_commas():
    assert parse_item_names("milk, eggs,,bread ") == ["milk", " eggs", "bread "]


@pytest.mark.parametrize("text", [None, "", "  ", "everyone", "Everyone", "all", "@everyone"])
def test_split_defaults_to_everyone(text):
    assert parse_split(text) == SplitRequest()


def test_split_me():
    assert parse_split("me") == SplitRequest(everyone=False, include_me=True)


def test_split_mentions_and_names_mixed():
    split = parse_split("<@1002> alex <@!1003>")

    assert split == SplitRequest(
        everyone=False,
        people=(
            PersonRef(discord_user_id=1002, name="<@1002>"),
            PersonRef(discord_user_id=1003, name="<@1003>"),
            PersonRef(name="alex"),
        ),
    )


def test_split_commas_allow_names_with_spaces():
    split = parse_split("me, Sam Lee, @Alex")

    assert split.include_me
    assert split.people == (PersonRef(name="Sam Lee"), PersonRef(name="Alex"))


def test_person_me_and_one_name():
    assert parse_person("me", ME) == PersonRef(discord_user_id=ME, name="You")
    assert parse_person("Sam", ME) == PersonRef(name="Sam")


@pytest.mark.parametrize("text", ["", "Sam Alex", "me Sam", "everyone"])
def test_person_needs_exactly_one(text):
    with pytest.raises(GroceryError, match="Name one person"):
        parse_person(text, ME)
