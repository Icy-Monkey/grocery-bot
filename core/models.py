"""Plain data types shared by every layer. No Discord, no SQL."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Person:
    """One member of a group."""

    id: int
    display_name: str
    discord_user_id: int | None  # None for pretend people added with /join-as

    @property
    def is_pretend(self) -> bool:
        return self.discord_user_id is None
