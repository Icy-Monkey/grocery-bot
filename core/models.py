"""Plain data types shared by every layer. No Discord, no SQL."""

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Person:
    """One member of a group."""

    id: int
    display_name: str
    discord_user_id: int | None  # None for pretend people added with /join-as
    has_left: bool = False  # True after /leave; kept so past trips still show their name

    @property
    def is_pretend(self) -> bool:
        return self.discord_user_id is None


class SplitType(str, Enum):
    """How an item was split when it was added (see docs/decisions/0005)."""

    EVERYONE = "everyone"  # the whole group; late joiners are added automatically
    ME = "me"  # only the person who added it
    PEOPLE = "people"  # specific people


@dataclass(frozen=True)
class Item:
    """Something on the list, or already bought on a trip."""

    id: int
    name: str
    price_cents: int | None  # None until someone sets the price
    split_type: SplitType
    added_by: int  # a Person id
    split_among: tuple[int, ...]  # Person ids, in the order they joined
    trip_id: int | None = None  # None while still on the list


@dataclass(frozen=True)
class Debt:
    """One person owing another for one trip."""

    id: int
    trip_id: int
    debtor_id: int
    creditor_id: int
    amount_cents: int
    settled: bool


@dataclass(frozen=True)
class Payment:
    """One person paying another back part of what they owe (/payback)."""

    id: int
    payer_id: int
    payee_id: int
    amount_cents: int
    settled: bool


@dataclass(frozen=True)
class Trip:
    """One /paid: everything on the list, bought by one person."""

    id: int
    paid_by: int  # a Person id
    total_cents: int
    created_at: str
    items: tuple[Item, ...]
    debts: tuple[Debt, ...]
