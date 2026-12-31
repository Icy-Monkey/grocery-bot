"""Use cases for the group's grocery store: pick one near you, and find products there.

The store itself (Kroger's API) is plugged in from outside as a StoreCatalog,
so this file never talks to the internet and tests can use a fake catalog.
"""

from dataclasses import dataclass
from typing import Protocol

from core.errors import GroceryError
from core.store import MAX_SEARCH_LENGTH, Search, StoreLocation, StoreProduct, best_matches, chain_word, search_for, zip_code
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

    def _require_catalog(self) -> StoreCatalog:
        if self._catalog is None:
            raise GroceryError(NOT_SET_UP)
        return self._catalog


def _zip(text: str) -> str:
    found = zip_code(text)
    if found is None:
        raise GroceryError("Give a 5-digit zip code, like 98105.")
    return found
