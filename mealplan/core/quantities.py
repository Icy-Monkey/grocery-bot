"""Reading and writing amounts like '1 1/2', '½', '2-3' or 'a', as exact Fractions.

Floats can't hold 1/3 exactly (1/3 cup tripled could print as 1.0000000000000002
cups), so every amount is a Fraction, just as grocery-bot keeps money in cents.
"""

import re
from dataclasses import dataclass
from fractions import Fraction

from mealplan.core.errors import MealPlanError

VULGAR = {
    "½": Fraction(1, 2), "⅓": Fraction(1, 3), "⅔": Fraction(2, 3), "¼": Fraction(1, 4),
    "¾": Fraction(3, 4), "⅕": Fraction(1, 5), "⅖": Fraction(2, 5), "⅗": Fraction(3, 5),
    "⅘": Fraction(4, 5), "⅙": Fraction(1, 6), "⅚": Fraction(5, 6), "⅛": Fraction(1, 8),
    "⅜": Fraction(3, 8), "⅝": Fraction(5, 8), "⅞": Fraction(7, 8),
}
WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "half": Fraction(1, 2),
}

_V = "[" + "".join(VULGAR) + "]"
# One amount. Order matters: try the longest forms first.
_SINGLE = (
    rf"(?:\d+(?:\s+|-)\d+\s*/\s*\d+"  # 1 1/2 or 1-1/2
    rf"|\d+\s*{_V}"  # 1½ or 1 ½
    rf"|\d+\s*/\s*\d+"  # 1/2
    rf"|{_V}"  # ½
    rf"|\d*\.\d+"  # 1.5 or .5
    rf"|\d+)"  # 2
)
_RANGE_SEPARATOR = r"(?:\s*[-–—]\s*|\s+(?:to|or)\s+)"
# The amount must end at a space, a letter ("200g"), "(" or the end: never inside "2-inch" or "1/2-inch".
_LEADING_NUMBER = re.compile(
    rf"\s*(?P<low>{_SINGLE})(?:{_RANGE_SEPARATOR}(?P<high>{_SINGLE}))?(?=$|[\s(]|[^\W\d_])"
)
_LEADING_WORD = re.compile(
    r"\s*(?P<word>" + "|".join(WORDS) + r")(?:\s+(?:a|an))?\s+(?!(?:few|couple|little|bit)\b)",
    re.IGNORECASE,
)

FRIENDLY_DENOMINATORS = {1, 2, 3, 4, 6, 8}  # shown as fractions; anything else as a decimal


@dataclass(frozen=True)
class LeadingQuantity:
    """What parse_leading found at the start of a line."""

    amount: Fraction | None  # None if the line doesn't start with an amount
    text: str  # the amount as written: '2-3', '1 1/2', 'a' ('' if none)
    rest: str  # everything after the amount, trimmed


def parse_amount(text: str) -> Fraction:
    """One amount, the whole string: '1 1/2' -> 3/2. Raises MealPlanError if it isn't one."""
    text = text.strip()
    if text.lower() in WORDS:
        return Fraction(WORDS[text.lower()])
    if (match := re.fullmatch(r"(\d+)(?:\s+|-)(\d+)\s*/\s*(\d+)", text)) is not None:
        whole, numerator, denominator = (int(group) for group in match.groups())
        return whole + _fraction(numerator, denominator, text)
    if (match := re.fullmatch(rf"(\d+)\s*({_V})", text)) is not None:
        return int(match.group(1)) + VULGAR[match.group(2)]
    if (match := re.fullmatch(r"(\d+)\s*/\s*(\d+)", text)) is not None:
        return _fraction(int(match.group(1)), int(match.group(2)), text)
    if text in VULGAR:
        return VULGAR[text]
    if re.fullmatch(r"\d*\.\d+|\d+", text):
        return Fraction(text)  # exact: Fraction("1.5") is 3/2, no float involved
    raise MealPlanError(f"'{text}' isn't an amount I understand. Try 2, 1.5, 1/2 or 1 1/2.")


def parse_leading(line: str) -> LeadingQuantity:
    """Split the amount off the front of a line: '2-3 cloves garlic' -> (3, '2-3', 'cloves garlic').

    A range keeps its upper bound, because a shopping list should buy enough.
    """
    match = _LEADING_NUMBER.match(line)
    if match is not None:
        low = parse_amount(match.group("low"))
        high = parse_amount(match.group("high")) if match.group("high") else None
        amount = max(low, high) if high is not None else low
        return LeadingQuantity(amount, match.group(0).strip(), line[match.end():].strip())
    match = _LEADING_WORD.match(line)
    if match is not None:
        return LeadingQuantity(Fraction(WORDS[match.group("word").lower()]), match.group(0).strip(), line[match.end():].strip())
    return LeadingQuantity(None, "", line.strip())


def format_amount(amount: Fraction, decimal: bool = False) -> str:
    """3/2 -> '1 1/2', 2 -> '2', 5/48 -> '0.1'. Kitchen fractions where they're friendly;
    decimal=True always gives a decimal (for metric: '1.5 kg', not '1 1/2 kg')."""
    if not decimal and amount.denominator in FRIENDLY_DENOMINATORS:
        whole, remainder = divmod(amount.numerator, amount.denominator)
        if remainder == 0:
            return str(whole)
        fraction = f"{remainder}/{amount.denominator}"
        return f"{whole} {fraction}" if whole else fraction
    hundredths = round(amount * 100)  # an int, still no float
    whole, cents = divmod(hundredths, 100)
    return f"{whole}.{cents:02d}".rstrip("0").rstrip(".")


def _fraction(numerator: int, denominator: int, text: str) -> Fraction:
    if denominator == 0:
        raise MealPlanError(f"'{text}' divides by zero. Check the amount.")
    return Fraction(numerator, denominator)
