"""Converting between typed amounts, whole cents, and display text.

Money is always an int number of cents inside the app (spec section 4, rule 1).
"""

import re

from core.errors import GroceryError

MAX_CENTS = 100_000_00  # $100,000: anything bigger is almost certainly a typo

# Commas are only allowed as thousands separators: 1,234 or 12,345.67
_THOUSANDS = re.compile(r"\$?\d{1,3}(,\d{3})+(\.\d{0,2})?")

# Optional $, then dollars, then optionally a dot and up to 2 cent digits.
# The lookahead (?=...) makes sure there's at least one digit somewhere.
_AMOUNT = re.compile(r"\$?(?=\.?\d)(\d*)(?:\.(\d{0,2}))?")


def parse_cents(text: str) -> int:
    """Turn input like '4.29', '$4.29', '$ 4.29', '4.5', '4', '4.' or '.99' into cents.

    Raises GroceryError for anything that isn't a valid, positive amount.
    """
    # Allow "$ 4.29" and "1,234.56", but never join digits: "4 29" stays invalid.
    cleaned = re.sub(r"^\$\s+", "$", text.strip())
    if "," in cleaned:
        if not _THOUSANDS.fullmatch(cleaned):
            raise GroceryError(f"'{text}' isn't a price I understand. Use a dot for cents, like 4.29.")
        cleaned = cleaned.replace(",", "")
    match = _AMOUNT.fullmatch(cleaned)
    if not match:
        raise GroceryError(f"'{text}' isn't a price I understand. Try something like 4.29 or $4.29.")
    dollars, cents = match.groups()
    total = int(dollars or "0") * 100 + int((cents or "0").ljust(2, "0"))
    if total == 0:
        raise GroceryError("A price has to be more than $0.00.")
    if total > MAX_CENTS:
        raise GroceryError(f"{format_cents(total)} looks too big for groceries. Check for a typo.")
    return total


def format_cents(cents: int) -> str:
    """Turn 429 into '$4.29' and 123456 into '$1,234.56'."""
    if cents < 0:
        return f"-{format_cents(-cents)}"
    dollars, remainder = divmod(cents, 100)
    return f"${dollars:,}.{remainder:02d}"
