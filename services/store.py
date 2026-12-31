"""Use cases for the group's grocery store: pick one near you, and find products there.

The store itself (Kroger's API) is plugged in from outside as a StoreCatalog,
so this file never talks to the internet and tests can use a fake catalog.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from core.errors import GroceryError
from core.store import MAX_SEARCH_LENGTH, Search, StoreLocation, StoreProduct, best_matches, chain_word, quantity, search_for, sells, zip_code
from storage.store import Storage

NOT_SET_UP = (
    "The store connection isn't set up yet. Whoever runs the bot can add a free Kroger app key "
    "(KROGER_CLIENT_ID and KROGER_CLIENT_SECRET in .env; see the README)."
)
NO_STORE = "Pick your store first, like `/store zip:98105 chain:QFC` or `@Grocery Bot use the fred meyer near 98107`."


class StoreCatalog(Protocol):
    """What the service needs from a store API (stores/kroger.py's KrogerClient has these)."""

    def find_stores(self, zip_code: str, chain: str | None = None, limit: int = 5) -> list[StoreLocation]: ...

    def search(self, term: str, location_id: str | None = None, limit: int = 10) -> list[StoreProduct]: ...


@dataclass(frozen=True)
class FindResult:
    store: StoreLocation
    query: str
    products: list[StoreProduct]  # best matches first
    cheapest: bool = False  # they asked for the cheapest: ranked by price per fl oz / lb / item
    on_sale: bool = False  # they asked what's on sale: sale items first


@dataclass(frozen=True)
class Estimate:
    """What the unpriced items on the list would roughly cost at the group's store."""

    store: StoreLocation
    cents: int  # the best match's price for each item found, times how many
    found: tuple[tuple[str, StoreProduct], ...]  # item name -> the product the estimate used
    not_found: tuple[str, ...]  # items the store didn't have (or that weren't checked)


MAX_ESTIMATE_ITEMS = 15  # each item is one search; keep /list quick


class StoreService:
    def __init__(self, storage: Storage, catalog: StoreCatalog | None) -> None:
        self._storage = storage
        self._catalog = catalog

    @property
    def catalog(self) -> StoreCatalog | None:
        return self._catalog

    @property
    def connected(self) -> bool:
        """True if a store API is set up (an app key is in .env)."""
        return self._catalog is not None

    def stores_near(self, zip_code: str, chain: str | None = None) -> list[StoreLocation]:
        """Stores near a zip code, optionally only one chain ('fred meyer', 'QFC')."""
        zip_code = _zip(zip_code)
        word = None
        if chain:
            word = chain_word(chain)
            if word is None:
                raise GroceryError(f"I only know Kroger's stores (like Fred Meyer and QFC), not {chain}.")
        stores = self._require_catalog().find_stores(zip_code, word)
        if not stores:
            raise GroceryError(
                f"I couldn't find {chain.strip() if chain else 'a Kroger store'} within 15 miles of {zip_code}. "
                "Kroger's stores include Fred Meyer, QFC, Ralphs, King Soopers, Smith's and Fry's."
            )
        return stores

    def choose_store(self, group_id: int, store: StoreLocation) -> StoreLocation:
        self._storage.set_store(group_id, store)
        return store

    def store_for(self, group_id: int) -> StoreLocation | None:
        return self._storage.get_store(group_id)

    def find(self, group_id: int, query: str, limit: int = 3) -> FindResult:
        """The best matches for an item at the group's store, with price, sale, aisle and stock."""
        return self.find_at(self.require_store(group_id), query, limit)

    def require_store(self, group_id: int) -> StoreLocation:
        self._require_catalog()
        store = self._storage.get_store(group_id)
        if store is None:
            raise GroceryError(NO_STORE)
        return store

    def find_at(self, store: StoreLocation, query: str, limit: int = 3, cheapest: bool = False) -> FindResult:
        """Like find, for a store you already have. Never touches the database, so the bot
        can run it on a helper thread while it waits for the store (SQLite stays on one thread)."""
        query = " ".join(query.split())
        if len(query) > MAX_SEARCH_LENGTH:
            raise GroceryError(f"That's a long name. Try a shorter one (under {MAX_SEARCH_LENGTH} letters), like `oat milk`.")
        search = search_for(query)
        if cheapest:
            search = Search(search.term, True, search.on_sale)
        # "Cheapest" needs more to compare: the store's top 10 for "milk" skips its own cheap brand.
        wide = search.cheapest or search.on_sale  # more to compare
        products = self._require_catalog().search(search.term, store.location_id, limit=50 if wide else 10)
        best = best_matches(products, search.term, limit, cheapest=search.cheapest, on_sale=search.on_sale)
        return FindResult(store, query, best, search.cheapest, search.on_sale)

    def estimate(self, store: StoreLocation, names: list[str]) -> Estimate:
        """Look up each item at the store (all at once) and add up the best matches' prices.
        Never touches the database, so it can run on a helper thread."""
        self._require_catalog()
        checked = names[:MAX_ESTIMATE_ITEMS]

        def best(name: str) -> StoreProduct | None:
            try:
                products = self.find_at(store, name, limit=1).products
            except GroceryError:
                return None  # one bad name ("2%") shouldn't spoil the estimate
            return products[0] if products and products[0].best_price_cents is not None else None

        with ThreadPoolExecutor(max_workers=5) as pool:
            matches = list(pool.map(best, checked))
        found = tuple((name, product) for name, product in zip(checked, matches) if product is not None)
        not_found = tuple(name for name, product in zip(checked, matches) if product is None) + tuple(names[len(checked):])
        cents = sum(product.best_price_cents * quantity(name) for name, product in found)
        return Estimate(store, cents, found, not_found)

    def require_sold(self, group_id: int, names: list[str]) -> None:
        """Items must be things the group's store sells (Jackson's rule: no PS5 unless Kroger has it).
        Does nothing without a store connection (no app key): then there's nothing to check against."""
        if self._catalog is None:
            return
        store = self._storage.get_store(group_id)
        if store is None:
            raise GroceryError("Pick your store first, so I can check it sells what you add: "
                               "`/store zip:98105 chain:QFC` (your zip, and Fred Meyer or QFC).")
        missing = self.not_sold_at(store, names)
        if missing:
            listed = ", ".join(f"**{name}**" for name in missing)
            example = missing[0]
            raise GroceryError(
                f"{store.short_name} doesn't seem to sell {listed}, so I left the list as it was. "
                f"Check the spelling, or look with `/find {example}`."
            )

    def not_sold_at(self, store: StoreLocation, names: list[str]) -> list[str]:
        """The names the store has nothing for (looked up all at once). Never touches the database."""
        catalog = self._require_catalog()

        def sold(name: str) -> bool:
            term = search_for(name).term
            try:
                return sells(catalog.search(term, store.location_id, limit=10), name) is not None
            except GroceryError:
                return False  # too short to search ("2%"), or the store is down: can't confirm it

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(sold, names))
        return [name for name, ok in zip(names, results) if not ok]

    def _require_catalog(self) -> StoreCatalog:
        if self._catalog is None:
            raise GroceryError(NOT_SET_UP)
        return self._catalog


def _zip(text: str) -> str:
    found = zip_code(text)
    if found is None:
        raise GroceryError("Give a 5-digit zip code, like 98105.")
    return found
