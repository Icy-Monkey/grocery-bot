"""Turning what someone typed in Discord into service inputs.

This is Discord-specific (the <@123> mention format), which is why it lives
in bot/ and not core/. Syntax rules: docs/decisions/0007-command-design.md.
"""

import re

from core.errors import GroceryError
from services.grocery import PersonRef, SplitRequest

_MENTION = re.compile(r"<@!?(\d+)>")
_EVERYONE_WORDS = {"everyone", "all", "@everyone"}


def parse_item_names(text: str) -> list[str]:
    """'milk, eggs, bread' -> ['milk', 'eggs', 'bread']"""
    return [part for part in text.split(",") if part.strip()]


def parse_split(text: str | None) -> SplitRequest:
    """Parse a split option: blank or 'everyone', 'me', or names and @mentions."""
    if text is None or not text.strip():
        return SplitRequest()
    people, include_me, everyone = _parse_people(text)
    if everyone:
        return SplitRequest()
    return SplitRequest(everyone=False, include_me=include_me, people=tuple(people))


def parse_person(text: str, my_account_id: int) -> PersonRef:
    """Parse an option that names exactly one person ('me', 'Sam', '@Sam')."""
    people, include_me, everyone = _parse_people(text)
    if include_me and not people and not everyone:
        return PersonRef(discord_user_id=my_account_id, name="You")
    if len(people) == 1 and not include_me and not everyone:
        return people[0]
    raise GroceryError("Name one person, like Sam or @Sam.")


def _parse_people(text: str) -> tuple[list[PersonRef], bool, bool]:
    """Split text into person references, plus flags for 'me' and 'everyone'."""
    people = [
        PersonRef(discord_user_id=int(account_id), name=f"<@{account_id}>")
        for account_id in _MENTION.findall(text)
    ]
    rest = _MENTION.sub(" ", text)
    # Commas separate names when present ("Sam Lee, Alex"); otherwise spaces do.
    words = rest.split(",") if "," in rest else rest.split()
    include_me = everyone = False
    for word in words:
        word = " ".join(word.split())
        if not word:
            continue
        lowered = word.casefold()
        if lowered == "me":
            include_me = True
        elif lowered in _EVERYONE_WORDS:
            everyone = True
        else:
            # A typed "@Sam" that isn't a real mention is just the name Sam.
            people.append(PersonRef(name=word.removeprefix("@")))
    return people, include_me, everyone
