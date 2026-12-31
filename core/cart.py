"""Rules for filling a shopper's Kroger cart from the list. Plain Python: no internet, no database.

The bot never buys anything: it puts the list into the shopper's own Kroger cart,
they check out in the Kroger app, and /paid splits the bill as usual.
"""

import re
import urllib.parse
from dataclasses import dataclass

from core.errors import GroceryError
from core.models import Item
from core.store import StoreProduct, quantity


def code_from_redirect(pasted: str) -> tuple[str, str]:
    """The (code, state) from the address Kroger sent the shopper to after logging in:
    'http://localhost:8000/callback?code=abc&state=xyz' (the whole address, or just its ?code=... part)."""
    # The address may come with words around it ("here: http://...") or in Discord's <...> or `...`
    found = re.search(r"[^\s<>`'\"]*(?:code|error)=[^\s<>`'\"]*", pasted)
    text = found.group(0) if found else ""
    query = urllib.parse.urlsplit(text).query if "://" in text else text.lstrip("?")
    values = urllib.parse.parse_qs(query)
    if values.get("error"):
        if values["error"][0] == "access_denied":
            raise GroceryError("You didn't allow Grocery Bot on Kroger's page, so nothing changed. "
                               "Run `/kroger link` if you want to try again.")
        raise GroceryError("Kroger said the login didn't work. Run `/kroger link` and try again.")
    code, state = values.get("code", [""])[0], values.get("state", [""])[0]
    if not re.fullmatch(r"[\w.\-~]{4,512}", code) or not re.fullmatch(r"[\w.\-~]{8,128}", state):
        raise GroceryError(
            "That doesn't look like the address Kroger sent you to. After logging in, copy the whole address "
            "from your browser (it starts with `http://localhost:8000/callback?code=`) and paste it here."
        )
    return code, state


@dataclass(frozen=True)
class ShopperLogin:
    """A shopper's Kroger login. The refresh token lasts for months and is saved (in the git-ignored
    database); the access token lasts about 30 minutes and is only kept in memory. Both are secrets:
    never shown or logged."""

    access_token: str
    refresh_token: str
    expires_at: float  # on the store client's clock

    def __repr__(self) -> str:  # so a stray print or log line can't leak the tokens
        return "ShopperLogin(<hidden>)"


@dataclass(frozen=True)
class CartLine:
    """One list item, and the store product that goes in the cart for it."""

    item: Item
    product: StoreProduct
    quantity: int

    @property
    def price_cents(self) -> int | None:
        """What this line costs at the store: price (or sale price) times how many."""
        price = self.product.best_price_cents
        return price * self.quantity if price is not None else None


def cart_line(item: Item, product: StoreProduct) -> CartLine | None:
    """A cart line for an item, or None if the product can't go in a cart (no UPC)."""
    if not product.upc:
        return None
    return CartLine(item, product, quantity(item.name))


def prices_to_fill(lines: list[CartLine]) -> dict[int, int]:
    """Item id -> the store price, for items on the list that don't have a price yet
    (so /paid can split right away; the shopper fixes any that differ with /price)."""
    return {line.item.id: line.price_cents for line in lines
            if line.item.price_cents is None and line.price_cents is not None}
