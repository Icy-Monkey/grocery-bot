"""Turning a shopping list into text to paste somewhere else."""

import re
from collections.abc import Sequence

from mealplan.core.shopping import ShoppingLine

# grocery-bot's limits (its core/items.py and services/grocery.py)
BOT_MAX_NAME = 50
BOT_MAX_ITEMS_PER_ADD = 20


def grocery_bot_commands(lines: Sequence[ShoppingLine], with_amounts: bool = True) -> list[str]:
    """'/add flour (1 1/4 cups), eggs (3)' lines for the Discord grocery bot.

    Commas separate items there, so names never contain one. Names longer than
    the bot allows drop the amount first, then get shortened. At most 20 items
    per command, so a long list becomes several commands.
    """
    items = [_bot_item(line, with_amounts) for line in lines]
    return [
        "/add " + ", ".join(items[start : start + BOT_MAX_ITEMS_PER_ADD])
        for start in range(0, len(items), BOT_MAX_ITEMS_PER_ADD)
    ]


def checklist(lines: Sequence[ShoppingLine]) -> str:
    """A plain-text checklist, e.g. for a notes app or a group chat."""
    return "\n".join(f"☐ {line.name} — {line.amount_text}" if line.amount_text else f"☐ {line.name}" for line in lines)


def _bot_item(line: ShoppingLine, with_amounts: bool) -> str:
    name = " ".join(line.name.replace(",", " ").split())
    item = f"{name} ({' + '.join(line.amounts)})" if with_amounts and line.amounts else name
    if len(item) > BOT_MAX_NAME:
        item = name[:BOT_MAX_NAME].rstrip()
    if re.fullmatch(r"#\d+", item):  # the bot reads '#7' as an item number
        item = f"item {item}"
    return item
