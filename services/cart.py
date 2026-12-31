"""Use cases for a shopper's Kroger cart: link their Kroger account, and fill their cart from the list.

The bot never buys anything. /cart puts the list into the cart of whoever runs it, they
check out in the Kroger app, and then /paid splits the bill as usual, so the others pay
them back (by Zelle or however they like). See docs/decisions/0014.

The Kroger calls are slow and SQLite only works on the thread that opened it, so each use
case comes in steps: the ones that read or write the database run on the bot's main thread,
and the middle step (only Kroger, never the database) can run on a helper thread:

    plan = carts.prepare(group_id, person)   # main thread: store, login, list
    filled = carts.fill(plan)                # helper thread: Kroger only
    result = carts.finish(group_id, filled)  # main thread: save prices and the login
"""

import secrets
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from core.cart import CartLine, ShopperLogin, cart_line, code_from_redirect, prices_to_fill
from core.errors import GroceryError, ShopperLoginExpired, StoreError
from core.models import Item, Person
from core.store import StoreLocation, StoreProduct, sells
from services.store import NOT_SET_UP, StoreService
from storage.store import Storage

LINK_MINUTES = 15  # a /kroger link works for this long
MAX_CART_ITEMS = 50  # one /cart fills at most this many items (Kroger is asked about each one)
NOT_LINKED = "Link your Kroger account first with `/kroger link`, so I can fill *your* cart."
EMPTY_LIST = "The list is empty, so there's nothing to put in a cart. Add things with `/add`."


class ShopperCart(Protocol):
    """What the cart needs from a store's API (KrogerClient has these)."""

    def login_url(self, redirect_uri: str, state: str) -> str: ...
    def finish_login(self, code: str, redirect_uri: str) -> ShopperLogin: ...
    def refresh_login(self, refresh_token: str) -> ShopperLogin: ...
    def add_to_cart(self, access_token: str, lines: list[tuple[str, int]]) -> None: ...


@dataclass(frozen=True)
class CartPlan:
    """Everything the slow step needs, read from the database beforehand."""

    person: Person
    store: StoreLocation
    refresh_token: str = field(repr=False)
    items: tuple[Item, ...]
    skipped: tuple[Item, ...]  # more than MAX_CART_ITEMS


@dataclass(frozen=True)
class FilledCart:
    """What happened at Kroger. Nothing is saved yet."""

    plan: CartPlan
    lines: tuple[CartLine, ...]  # what went into the cart
    not_found: tuple[Item, ...]  # the store had nothing that matched (or nothing with a barcode)
    new_refresh_token: str | None = field(default=None, repr=False)  # Kroger may hand out a new one
    login_ended: bool = False  # Kroger refused the saved login: it's deleted in finish()


@dataclass(frozen=True)
class CartResult:
    """What /cart tells the shopper."""

    store: StoreLocation
    lines: tuple[CartLine, ...]
    not_found: tuple[Item, ...]
    skipped: tuple[Item, ...]
    priced: tuple[Item, ...]  # items that now have the store price

    @property
    def total_cents(self) -> int:
        """Roughly what the cart costs (lines without a store price aren't counted)."""
        return sum(line.price_cents or 0 for line in self.lines)


@dataclass
class _Pending:
    person_id: int
    expires_at: float


class CartService:
    def __init__(
        self,
        storage: Storage,
        stores: StoreService,
        cart: ShopperCart | None,
        redirect_uri: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._storage = storage
        self._stores = stores
        self._cart = cart
        self.redirect_uri = redirect_uri
        self._clock = clock
        self._pending: dict[str, _Pending] = {}  # state -> who asked; in memory, so a restart ends old links

    @property
    def connected(self) -> bool:
        return self._cart is not None

    # --- Linking a Kroger account ---

    def login_link(self, person: Person) -> str:
        """A one-time Kroger login link for this person. Show it to them only (it's tied to them)."""
        cart = self._require_cart()
        now = self._clock()
        self._pending = {state: p for state, p in self._pending.items() if p.expires_at > now}
        state = secrets.token_urlsafe(24)  # random and unguessable, so nobody can finish someone else's link
        self._pending[state] = _Pending(person.id, now + LINK_MINUTES * 60)
        return cart.login_url(self.redirect_uri, state)

    def check_pasted(self, person: Person, pasted: str) -> str:
        """Main thread. The code from the address the person pasted, if it answers *their* link.
        The link is used up either way."""
        self._require_cart()
        code, state = code_from_redirect(pasted)
        pending = self._pending.get(state)
        if pending is None or pending.person_id != person.id:
            raise GroceryError("That login isn't one I sent you (or it was already used). "
                               "Run `/kroger link` and use the new link.")
        del self._pending[state]
        if pending.expires_at <= self._clock():
            raise GroceryError(f"That link was more than {LINK_MINUTES} minutes old. Run `/kroger link` for a new one.")
        return code

    def exchange(self, code: str) -> ShopperLogin:
        """Helper thread: Kroger swaps the code for the person's login. No database."""
        return self._require_cart().finish_login(code, self.redirect_uri)

    def save_login(self, person: Person, login: ShopperLogin) -> None:
        """Main thread."""
        if not login.refresh_token:
            raise StoreError("Kroger logged you in but didn't let me stay logged in. Try `/kroger link` again.")
        self._storage.save_kroger_login(person.id, login.refresh_token, _utc_now())

    def is_linked(self, person: Person) -> bool:
        return self._storage.kroger_login(person.id) is not None

    def unlink(self, person: Person) -> bool:
        """Forget this person's Kroger login. True if there was one."""
        return self._storage.delete_kroger_login(person.id)

    # --- Filling the cart ---

    def prepare(self, group_id: int, person: Person) -> CartPlan:
        """Main thread: check everything that doesn't need Kroger, so mistakes show up fast."""
        self._require_cart()
        store = self._stores.require_store(group_id)
        refresh_token = self._storage.kroger_login(person.id)
        if refresh_token is None:
            raise GroceryError(NOT_LINKED)
        items = self._storage.open_items(group_id)
        if not items:
            raise GroceryError(EMPTY_LIST)
        return CartPlan(person, store, refresh_token, tuple(items[:MAX_CART_ITEMS]), tuple(items[MAX_CART_ITEMS:]))

    def fill(self, plan: CartPlan) -> FilledCart:
        """Helper thread: match each item at the store and add the matches to the person's cart.
        Never touches the database."""
        cart = self._require_cart()
        try:
            login = cart.refresh_login(plan.refresh_token)
        except ShopperLoginExpired:
            return FilledCart(plan, (), (), login_ended=True)

        def match(item: Item) -> StoreProduct | None:
            try:
                products = self._stores.find_at(plan.store, item.name, limit=1).products
            except StoreError:
                raise  # Kroger is down: stop, rather than fill half a cart
            except GroceryError:
                return None  # a name too short to search ("2%")
            # best_matches only ranks: check the winner really is the item ('ps5' -> a random product otherwise)
            return sells(products, item.name)

        with ThreadPoolExecutor(max_workers=5) as pool:
            products = list(pool.map(match, plan.items))
        lines, not_found = [], []
        for item, product in zip(plan.items, products):
            line = cart_line(item, product) if product is not None else None
            (lines.append(line) if line else not_found.append(item))
        if lines:
            try:
                cart.add_to_cart(login.access_token, [(line.product.upc, line.quantity) for line in lines])
            except ShopperLoginExpired:
                return FilledCart(plan, (), (), login_ended=True)
        new_token = login.refresh_token if login.refresh_token != plan.refresh_token else None
        return FilledCart(plan, tuple(lines), tuple(not_found), new_token)

    def finish(self, group_id: int, filled: FilledCart) -> CartResult:
        """Main thread: keep Kroger's new login, and give unpriced items the store price
        (the shopper fixes any that rang up differently with /price before /paid)."""
        person = filled.plan.person
        if filled.login_ended:
            self._storage.delete_kroger_login(person.id)
            raise GroceryError("Your Kroger login has ended, so I couldn't fill your cart. "
                               "Run `/kroger link` to log in again, then `/cart`.")
        if filled.new_refresh_token:
            self._storage.save_kroger_login(person.id, filled.new_refresh_token, _utc_now())
        still_open = {item.id: item for item in self._storage.open_items(group_id)}
        priced = []
        for item_id, cents in prices_to_fill(list(filled.lines)).items():
            item = still_open.get(item_id)
            if item is not None and item.price_cents is None:  # nobody priced it or paid for it meanwhile
                self._storage.set_item_price(item_id, cents)
                priced.append(self._storage.get_item(item_id))
        return CartResult(filled.plan.store, filled.lines, filled.not_found, filled.plan.skipped, tuple(priced))

    def _require_cart(self) -> ShopperCart:
        if self._cart is None:
            raise GroceryError(NOT_SET_UP)
        return self._cart


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
