"""Reading an ingredient line: '2 (14 oz) cans diced tomatoes, drained' ->
amount 2, unit can, name 'diced tomatoes', note '14 oz, drained'.

The line as the user wrote it is what gets saved; it's parsed again whenever
it's needed. So a smarter parser later improves every saved recipe for free.
"""

import re
from dataclasses import dataclass
from fractions import Fraction

from mealplan.core.errors import MealPlanError
from mealplan.core.quantities import format_amount, parse_leading
from mealplan.core.units import Unit, split_unit

_BULLET = re.compile(r"^\s*(?:[-*•▢☐□◦‣]|\d+[.)])\s+")  # "- ", "• ", "▢ " (recipe sites), "1. "
_PARENTHESES = re.compile(r"^\(([^)]*)\)\s*")
_SIZE_WORDS = re.compile(
    r"^(?P<size>extra[- ]large|small|medium|large|big|heaping|heaped|level|scant|generous|good)\s+",
    re.IGNORECASE,
)
_TRAILING_NOTE = re.compile(
    r"\s+(?P<note>to taste|as needed|optional|for (?:serving|garnish|garnishing|frying|greasing|dusting|the pan)"
    r"|plus more.*)$",
    re.IGNORECASE,
)
_TRAILING_PARENTHESES = re.compile(r"\s*\(([^)]*)\)$")


@dataclass(frozen=True)
class Ingredient:
    line: str  # exactly what was written
    amount: Fraction | None  # None for 'salt to taste'
    unit: Unit | None  # None for '3 eggs'
    name: str  # 'diced tomatoes'
    note: str  # '14 oz, drained'

    @property
    def key(self) -> str:
        """What the shopping list matches on: 'Eggs' and 'egg' are the same thing."""
        return name_key(self.name)


def parse_ingredient(line: str) -> Ingredient:
    """Read one ingredient line. Unusual text never fails: it all ends up in the name."""
    text = _BULLET.sub("", line).strip()
    notes: list[str] = []

    leading = parse_leading(text)
    amount, rest = leading.amount, leading.rest
    rest = _take_parentheses(rest, notes)  # "2 (14 oz) cans ..."
    rest = _take_size(rest, notes)  # "1 large onion", "1 heaping tbsp"
    unit, rest = split_unit(rest) if amount is not None else (None, rest)
    rest = _take_parentheses(rest, notes)  # "1 can (15 oz) beans"
    rest = re.sub(r"^of\s+", "", rest, flags=re.IGNORECASE)  # "1 cup of rice"

    name, _, after_comma = rest.partition(",")
    name = name.strip()
    if (match := _TRAILING_NOTE.search(name)) is not None:  # "salt to taste"
        notes.append(match.group("note"))
        name = name[: match.start()]
    if (match := _TRAILING_PARENTHESES.search(name)) is not None:  # "butter (softened)"
        notes.append(match.group(1).strip())
        name = name[: match.start()]
    if after_comma.strip():
        notes.append(after_comma.strip())
    if amount is None and unit is None:
        name = name or text
    return Ingredient(line=line.strip(), amount=amount, unit=unit, name=" ".join(name.split()), note=", ".join(notes))


def is_heading(line: str) -> bool:
    """'For the sauce:' groups the lines under it. It's shown with the recipe,
    but it isn't an ingredient: never bought, scaled or added up."""
    return line.strip().endswith(":")


def check_ingredient_lines(lines: list[str]) -> list[str]:
    """Tidy the lines of a recipe form and check each names an ingredient (or is a heading)."""
    cleaned = [" ".join(line.split()) for line in lines if line.strip()]
    for line in cleaned:
        if not is_heading(line):
            ingredient = parse_ingredient(line)  # also raises on amounts like 1/0
            if not ingredient.name:
                raise MealPlanError(f"'{line}' has an amount but no ingredient. Write it like '2 cups flour'.")
        if len(line) > 200:
            raise MealPlanError(f"Ingredient lines can be at most 200 characters: '{line[:40]}...'")
    return cleaned


def describe(ingredient: Ingredient, amount: Fraction | None = None) -> str:
    """Write an ingredient back out, optionally with a different (scaled) amount."""
    if amount is None or ingredient.amount is None:
        return ingredient.line
    metric = ingredient.unit is not None and ingredient.unit.system == "metric"
    parts = [format_amount(amount, decimal=metric)]
    if ingredient.unit is not None:
        parts.append(ingredient.unit.label(amount))
    parts.append(ingredient.name)
    text = " ".join(parts)
    return f"{text}, {ingredient.note}" if ingredient.note else text


def name_key(name: str) -> str:
    """'Cherry Tomatoes' -> 'cherry tomato'. The same simple rules turn singular and
    plural into the same key; the key doesn't have to be real English, only consistent."""
    words = re.sub(r"[^\w\s-]", "", name.lower()).split()
    if not words:
        return ""
    last = words[-1]
    if len(last) > 3 and last.endswith("s") and not last.endswith(("ss", "us")):
        last = last[:-1]  # eggs -> egg, tomatoes -> tomatoe, berries -> berrie
    if last.endswith("ie"):
        last = last[:-2] + "y"  # berrie -> berry, cookie -> cooky (both forms agree)
    elif last.endswith(("oe", "xe", "che", "she", "sse", "ze")):
        last = last[:-1]  # tomatoe -> tomato, boxe -> box, peache -> peach, glasse -> glass
    return " ".join([*words[:-1], last])


def _take_parentheses(text: str, notes: list[str]) -> str:
    match = _PARENTHESES.match(text)
    if match is None:
        return text
    notes.append(match.group(1).strip())
    return text[match.end():]


def _take_size(text: str, notes: list[str]) -> str:
    match = _SIZE_WORDS.match(text)
    if match is None:
        return text
    notes.append(match.group("size").lower())
    return text[match.end():]
