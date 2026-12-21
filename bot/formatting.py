"""Turning service results into Discord message text. No math, no rules:
anything computed here was already computed by core/ or services/."""

from collections.abc import Mapping, Sequence

from discord.utils import escape_markdown

from core.models import Item, Person, SplitType
from core.money import format_cents
from services.grocery import JoinResult, ShoppingList

MAX_MESSAGE_LENGTH = 2000  # Discord's limit for one message


def fit_message(text: str) -> str:
    """Trim a message to Discord's length limit."""
    if len(text) <= MAX_MESSAGE_LENGTH:
        return text
    return text[: MAX_MESSAGE_LENGTH - 2] + " …"


def name(person: Person) -> str:
    """A person's name, safe to put in a message (no accidental **bold** etc.)."""
    return escape_markdown(person.display_name)


def item_name(item: Item) -> str:
    return escape_markdown(item.name)


def names(people: Sequence[Person]) -> str:
    """'Sam', 'Sam and Alex', or 'Jackson, Sam and Alex'."""
    parts = [name(person) for person in people]
    if len(parts) <= 2:
        return " and ".join(parts)
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


def describe_split(item: Item, people: Mapping[int, Person]) -> str:
    """'everyone', 'Jackson only', or 'Sam and Alex'."""
    sharing = [people[person_id] for person_id in item.split_among if person_id in people]
    covers_everyone = set(item.split_among) == set(people)
    if covers_everyone and (item.split_type is SplitType.EVERYONE or len(sharing) > 1):
        return "everyone"
    if len(sharing) == 1:
        return f"{name(sharing[0])} only"
    return names(sharing)


def price_text(item: Item) -> str:
    return format_cents(item.price_cents) if item.price_cents is not None else "no price yet"


def item_line(item: Item, people: Mapping[int, Person]) -> str:
    return f"`#{item.id}` **{item_name(item)}** · {price_text(item)} · {describe_split(item, people)}"


# --- Replies for specific commands ---


def joined(result: JoinResult, pretend: bool = False) -> str:
    who = name(result.person)
    size = f"The group now has {result.group_size} {'person' if result.group_size == 1 else 'people'}."
    first = f"Added pretend roommate {who} (test mode)." if pretend else f"Welcome, {who}!"
    lines = [f"{first} {size}"]
    if result.added_to:
        item_names = ", ".join(f"**{item_name(item)}**" for item in result.added_to)
        example = result.added_to[0].name
        lines.append(
            f"{who} is now part of the split for: {item_names}. "
            f"To leave {who} out of one, use `/exclude {example} {result.person.display_name}`."
        )
    return "\n".join(lines)


def added(items: Sequence[Item], people: Mapping[int, Person]) -> str:
    split = describe_split(items[0], people)
    if len(items) == 1:
        item = items[0]
        price = f" ({format_cents(item.price_cents)})" if item.price_cents is not None else ""
        return f"Added **{item_name(item)}**{price} `#{item.id}`, split among {split}."
    listed = ", ".join(f"**{item_name(item)}**" for item in items)
    return f"Added {len(items)} items: {listed}. Each is split among {split}."


def shopping_list(shopping: ShoppingList) -> str:
    if not shopping.items:
        return "The list is empty. Add something with `/add milk`."
    count = len(shopping.items)
    lines = [f"🛒 **Grocery list** ({count} item{'s' if count != 1 else ''})"]
    lines += [item_line(item, shopping.people) for item in shopping.items]
    footer = f"Total so far: **{format_cents(shopping.total_cents)}**"
    missing = len(shopping.unpriced)
    if missing:
        footer += f" · {missing} item{'s' if missing != 1 else ''} still need{'s' if missing == 1 else ''} a price (`/price`)"
    lines.append(footer)
    return "\n".join(lines)
