"""Tests for services/store.py with a fake store catalog (no internet)."""

import pytest

from core.errors import GroceryError
from core.store import StoreLocation, StoreProduct
from services.store import StoreService

BALLARD = StoreLocation("70100023", "FRED MEYER", "Fred Meyer - Ballard", "915 NW 45th St, Seattle, WA 98107")
U_VILLAGE = StoreLocation("70500822", "QFC", "QFC - University Village", "2746 NE 45th St, Seattle, WA 98105")


def product(description, price, brand="", stock="HIGH"):
    return StoreProduct(description, "upc-" + description, description, brand, "1 gal", price, None, "Aisle 12", stock)


class FakeCatalog:
    def __init__(self):
        self.searches = []

    def find_stores(self, zip_code, chain=None, limit=5):
        stores = [BALLARD, U_VILLAGE]
        return [store for store in stores if chain is None or chain in store.chain]

    def search(self, term, location_id=None, limit=10):
        self.searches.append((term, location_id))
        return [product("Horizon Organic Milk", 599, "Horizon"), product("Kroger 2% Milk", 349, "Kroger"),
                product("Lactaid 2% Milk", 499, "Lactaid")]


@pytest.fixture
def stores(storage):
    return StoreService(storage, FakeCatalog())


@pytest.fixture
def group(service):
    return service.group_for_server(123)


def test_find_stores_by_chain(stores):
    assert stores.stores_near("98105", "qfc") == [U_VILLAGE]
    assert stores.stores_near("98105", "Fred Meyer") == [BALLARD]


@pytest.mark.parametrize("zip_code, chain, message", [
    ("981", None, "5-digit"), ("98105", "safeway", "only know Kroger"),
])
def test_bad_store_requests(stores, zip_code, chain, message):
    with pytest.raises(GroceryError, match=message):
        stores.stores_near(zip_code, chain)


def test_choose_and_remember_a_store(stores, group):
    assert stores.store_for(group) is None
    stores.choose_store(group, U_VILLAGE)
    assert stores.store_for(group) == U_VILLAGE
    stores.choose_store(group, BALLARD)  # change it
    assert stores.store_for(group) == BALLARD


def test_find_at_the_groups_store(stores, group):
    stores.choose_store(group, BALLARD)
    result = stores.find(group, "Lactaid 2% milk")
    assert result.store == BALLARD and result.products[0].brand == "Lactaid"
    assert stores._catalog.searches == [("Lactaid 2% milk", "70100023")]


def test_find_searches_without_the_amount(stores, group):
    stores.choose_store(group, BALLARD)
    stores.find(group, "milk (2 gallons)")
    assert stores._catalog.searches[-1] == ("milk", "70100023")


def test_find_needs_a_store(stores, group):
    with pytest.raises(GroceryError, match="Pick your store first"):
        stores.find(group, "milk")


def test_without_an_app_key_it_says_how_to_set_it_up(storage, group):
    stores = StoreService(storage, None)
    assert not stores.connected
    with pytest.raises(GroceryError, match="KROGER_CLIENT_ID"):
        stores.stores_near("98105")


def test_zip_plus_four_and_squashed_chain(stores):
    assert stores.stores_near("98105-1234", "QFC") == [U_VILLAGE]
    assert stores.stores_near("98105", "fredmeyer") == [BALLARD]


def test_find_searches_the_trimmed_words(stores, group):
    stores.choose_store(group, BALLARD)
    stores.find(group, "a dozen eggs 🥚")
    assert stores._catalog.searches[-1] == ("eggs", "70100023")


def test_find_the_cheapest(stores, group):
    stores.choose_store(group, BALLARD)
    result = stores.find(group, "cheapest milk")
    assert result.products[0].brand == "Kroger" and result.query == "cheapest milk"


def test_very_long_names_are_refused(stores, group):
    stores.choose_store(group, BALLARD)
    with pytest.raises(GroceryError, match="long name"):
        stores.find(group, "milk" * 30)


def test_no_stores_nearby_says_which_chains_exist(storage):
    class Empty(FakeCatalog):
        def find_stores(self, zip_code, chain=None, limit=5):
            return []

    with pytest.raises(GroceryError, match="within 15 miles of 10001. Kroger's stores include Fred Meyer, QFC"):
        StoreService(storage, Empty()).stores_near("10001")


class PricedCatalog(FakeCatalog):
    """Each search finds one product named after the search, at a price set per word."""

    PRICES = {"milk": 349, "avocados": 150, "eggs": 479}

    def search(self, term, location_id=None, limit=10):
        self.searches.append((term, location_id))
        if len(term) < 3:  # like the real KrogerClient
            from core.errors import StoreError
            raise StoreError("Search with at least 3 letters, like `eggs`.")
        price = self.PRICES.get(term)
        return [product(f"Store {term}", price)] if price else []


def test_estimate_adds_best_prices_times_quantity(storage):
    stores = StoreService(storage, PricedCatalog())
    estimate = stores.estimate(BALLARD, ["milk", "avocados (3)", "unobtainium", "eggs (dozen)"])
    assert estimate.cents == 349 + 3 * 150 + 479
    assert [name for name, _ in estimate.found] == ["milk", "avocados (3)", "eggs (dozen)"]
    assert estimate.not_found == ("unobtainium",)


def test_estimate_skips_bad_names_and_caps_the_searches(storage):
    from services.store import MAX_ESTIMATE_ITEMS

    catalog = PricedCatalog()
    stores = StoreService(storage, catalog)
    names = ["2%"] + ["milk"] * 20  # "2%" is too short to search: not found, no crash
    estimate = stores.estimate(BALLARD, names)
    assert len(catalog.searches) == MAX_ESTIMATE_ITEMS  # only the first 15 are looked up
    assert estimate.not_found[0] == "2%" and len(estimate.not_found) == 1 + len(names) - MAX_ESTIMATE_ITEMS


class ShelfCatalog(FakeCatalog):
    """A small store: milk, eggs and avocados."""

    SHELF = ["Kroger 2% Milk", "Large Brown Eggs", "Fresh Avocado"]

    def search(self, term, location_id=None, limit=10):
        self.searches.append((term, location_id))
        return [product(name, 299) for name in self.SHELF]


def test_require_sold_lets_real_groceries_through(storage, group):
    stores = StoreService(storage, ShelfCatalog())
    stores.choose_store(group, BALLARD)
    stores.require_sold(group, ["milk", "avocados (2)", "eggs (dozen)"])  # no error


def test_require_sold_names_what_the_store_lacks(storage, group):
    stores = StoreService(storage, ShelfCatalog())
    stores.choose_store(group, BALLARD)
    with pytest.raises(GroceryError) as error:
        stores.require_sold(group, ["milk", "ps5", "lego"])
    assert str(error.value) == (
        "Fred Meyer - Ballard doesn't seem to sell **ps5**, **lego**, so I left the list as it was. "
        "Check the spelling, or look with `/find ps5`."
    )


def test_require_sold_needs_a_store_when_connected(storage, group):
    with pytest.raises(GroceryError, match="Pick your store first"):
        StoreService(storage, ShelfCatalog()).require_sold(group, ["milk"])


def test_require_sold_does_nothing_without_an_app_key(storage, group):
    StoreService(storage, None).require_sold(group, ["ps5"])  # nothing to check against


def test_the_grocery_service_checks_adds_and_renames(storage):
    from services.grocery import GroceryService
    from services.grocery import SplitRequest

    stores = StoreService(storage, ShelfCatalog())
    grocery = GroceryService(storage, item_check=stores.require_sold)
    group = grocery.group_for_server(5)
    stores.choose_store(group, BALLARD)
    me = grocery.join(group, 1, "Jackson").person
    [milk] = grocery.add_items(group, me, ["milk"], None, SplitRequest())
    with pytest.raises(GroceryError, match="ps5"):
        grocery.add_items(group, me, ["ps5"], None, SplitRequest())
    with pytest.raises(GroceryError, match="lego"):
        grocery.rename_item(group, milk.id, "lego")
    assert grocery.rename_item(group, milk.id, "2% milk").name == "2% milk"
    assert [item.name for item in grocery.shopping_list(group).items] == ["2% milk"]
