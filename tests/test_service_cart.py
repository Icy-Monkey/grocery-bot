"""Tests for services/cart.py: linking a Kroger account and filling the cart (fake Kroger, no internet)."""

import pytest

from core.cart import ShopperLogin
from core.errors import GroceryError, ShopperLoginExpired, StoreError
from core.models import SplitType
from core.store import StoreLocation, StoreProduct
from services.cart import LINK_MINUTES, CartService
from services.grocery import SplitRequest
from services.store import StoreService

QFC = StoreLocation("70500822", "QFC", "QFC - University Village", "2746 NE 45th St, Seattle, WA 98105")
REDIRECT = "http://localhost:8000/callback"

SHELF = {  # what the fake store has for each search
    "milk": [StoreProduct("m", "0001", "Kroger 2% Milk", "Kroger", "1 gal", 349, None, None, "HIGH")],
    "eggs": [StoreProduct("e", "0002", "Kroger Large Eggs", "Kroger", "12 ct", 429, 399, None, "HIGH")],
    "avocados": [StoreProduct("a", "0003", "Hass Avocado", "", "1 each", 150, None, None, "HIGH")],
    "bread": [StoreProduct("b", "", "Bakery Sourdough Bread", "", "1 loaf", 499, None, None, "HIGH")],  # no barcode
    "ps5": [StoreProduct("x", "0009", "Kroger Paper Towels", "Kroger", "6 ct", 899, None, None, "HIGH")],
}


class FakeKroger:
    """Both halves of the Kroger client: products (StoreCatalog) and a shopper's cart (ShopperCart)."""

    def __init__(self):
        self.cart, self.down, self.refused = [], False, False

    def find_stores(self, zip_code, chain=None, limit=5):
        return [QFC]

    def search(self, term, location_id=None, limit=10):
        if self.down:
            raise StoreError("Kroger isn't answering right now.")
        return SHELF.get(term, [])

    def login_url(self, redirect_uri, state):
        return f"https://kroger.test/authorize?state={state}"

    def finish_login(self, code, redirect_uri):
        if code != "good-code":
            raise ShopperLoginExpired("Your Kroger login has ended.")
        return ShopperLogin("access-1", "refresh-1", 0)

    def refresh_login(self, refresh_token):
        if refresh_token != "refresh-1" or self.refused:
            raise ShopperLoginExpired("Your Kroger login has ended.")
        return ShopperLogin("access-2", "refresh-NEW", 0)

    def add_to_cart(self, access_token, lines):
        assert access_token == "access-2"
        self.cart.extend(lines)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def kroger():
    return FakeKroger()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def carts(storage, kroger, clock):
    stores = StoreService(storage, kroger)
    return CartService(storage, stores, kroger, REDIRECT, clock)


@pytest.fixture
def group(service, storage):
    group_id = service.group_for_server(123)
    storage.set_store(group_id, QFC)
    return group_id


@pytest.fixture
def jackson(service, group):
    return service.join(group, 11, "Jackson").person


@pytest.fixture
def sam(service, group):
    return service.join(group, 22, "Sam").person


def state_of(link):
    return link.split("state=")[1]


def linked(carts, person):
    """Log `person` in to the fake Kroger, the way /kroger link and /kroger finish do."""
    state = state_of(carts.login_link(person))
    code = carts.check_pasted(person, f"{REDIRECT}?code=good-code&state={state}")
    carts.save_login(person, carts.exchange(code))


def build(carts, group, person):
    return carts.finish(group, carts.fill(carts.prepare(group, person)))


# --- Linking ---

def test_link_then_finish_saves_the_login(carts, storage, jackson):
    assert not carts.is_linked(jackson)
    linked(carts, jackson)
    assert carts.is_linked(jackson)
    assert storage.kroger_login(jackson.id) == "refresh-1"


def test_each_link_is_new_and_unguessable(carts, jackson):
    first, second = state_of(carts.login_link(jackson)), state_of(carts.login_link(jackson))
    assert first != second
    assert len(first) >= 30


def test_someone_else_cant_finish_your_link(carts, jackson, sam):
    state = state_of(carts.login_link(jackson))
    with pytest.raises(GroceryError, match="isn't one I sent you"):
        carts.check_pasted(sam, f"{REDIRECT}?code=good-code&state={state}")


def test_a_link_works_once(carts, jackson):
    pasted = f"{REDIRECT}?code=good-code&state={state_of(carts.login_link(jackson))}"
    carts.check_pasted(jackson, pasted)
    with pytest.raises(GroceryError, match="already used"):
        carts.check_pasted(jackson, pasted)


def test_an_old_link_has_expired(carts, clock, jackson):
    state = state_of(carts.login_link(jackson))
    clock.now += LINK_MINUTES * 60 + 1
    with pytest.raises(GroceryError, match="more than 15 minutes old"):
        carts.check_pasted(jackson, f"{REDIRECT}?code=good-code&state={state}")


def test_unlink(carts, jackson):
    linked(carts, jackson)
    assert carts.unlink(jackson) is True
    assert not carts.is_linked(jackson)
    assert carts.unlink(jackson) is False


def test_without_a_kroger_key_nothing_works(storage, jackson):
    carts = CartService(storage, StoreService(storage, None), None, REDIRECT)
    with pytest.raises(GroceryError, match="isn't set up"):
        carts.login_link(jackson)


# --- Filling the cart ---

def add(service, group, person, *names):
    return service.add_items(group, person, list(names), None, SplitRequest())


def test_the_list_goes_into_the_cart(carts, service, kroger, group, jackson, sam):
    linked(carts, jackson)
    add(service, group, jackson, "milk", "avocados (3)")
    result = build(carts, group, jackson)
    assert kroger.cart == [("0001", 1), ("0003", 3)]
    assert [line.item.name for line in result.lines] == ["milk", "avocados (3)"]
    assert result.total_cents == 349 + 3 * 150
    assert result.not_found == ()


def test_unpriced_items_get_the_store_price_and_others_keep_theirs(carts, service, group, jackson, sam):
    linked(carts, jackson)
    add(service, group, jackson, "milk")
    service.add_items(group, jackson, ["eggs"], 500, SplitRequest())
    result = build(carts, group, jackson)
    assert [(item.name, item.price_cents) for item in result.priced] == [("milk", 349)]
    prices = {item.name: item.price_cents for item in service.shopping_list(group).items}
    assert prices == {"milk": 349, "eggs": 500}


def test_things_the_store_lacks_are_listed_not_guessed(carts, service, storage, kroger, group, jackson):
    linked(carts, jackson)
    add(service, group, jackson, "milk")
    # added before the store check (or with no store key): must not become paper towels
    storage.add_items(group, ["ps5", "bread"], None, SplitType.EVERYONE, jackson.id, [jackson.id])
    result = build(carts, group, jackson)
    assert kroger.cart == [("0001", 1)]
    assert [item.name for item in result.not_found] == ["ps5", "bread"]


def test_kroger_may_hand_out_a_new_login(carts, service, storage, group, jackson):
    linked(carts, jackson)
    add(service, group, jackson, "milk")
    build(carts, group, jackson)
    assert storage.kroger_login(jackson.id) == "refresh-NEW"


def test_an_ended_login_is_forgotten(carts, service, storage, kroger, group, jackson):
    linked(carts, jackson)
    add(service, group, jackson, "milk")
    kroger.refused = True
    with pytest.raises(GroceryError, match="Kroger login has ended"):
        build(carts, group, jackson)
    assert storage.kroger_login(jackson.id) is None
    assert kroger.cart == []


def test_when_kroger_is_down_nothing_is_half_done(carts, service, kroger, group, jackson):
    linked(carts, jackson)
    add(service, group, jackson, "milk", "eggs")
    kroger.down = True
    with pytest.raises(StoreError, match="isn't answering"):
        build(carts, group, jackson)
    assert kroger.cart == []
    assert all(item.price_cents is None for item in service.shopping_list(group).items)


def test_you_need_to_link_kroger_first(carts, service, group, jackson):
    add(service, group, jackson, "milk")
    with pytest.raises(GroceryError, match="Link your Kroger account first"):
        carts.prepare(group, jackson)


def test_an_empty_list_has_nothing_for_the_cart(carts, group, jackson):
    linked(carts, jackson)
    with pytest.raises(GroceryError, match="The list is empty"):
        carts.prepare(group, jackson)


def test_the_group_needs_a_store(carts, service):
    other = service.group_for_server(999)  # never ran /store
    person = service.join(other, 11, "Jackson").person
    linked(carts, person)
    with pytest.raises(GroceryError, match="Pick your store first"):
        carts.prepare(other, person)


def test_an_item_priced_while_the_cart_filled_keeps_that_price(carts, service, group, jackson):
    linked(carts, jackson)
    [milk] = add(service, group, jackson, "milk")
    filled = carts.fill(carts.prepare(group, jackson))
    service.set_price_by_id(group, milk.id, 300)  # someone ran /price in the meantime
    result = carts.finish(group, filled)
    assert result.priced == ()
    assert service.open_item(group, milk.id).price_cents == 300


def test_the_login_never_shows_in_a_printout(carts, service, group, jackson):
    linked(carts, jackson)
    add(service, group, jackson, "milk")
    plan = carts.prepare(group, jackson)
    assert "refresh-1" not in repr(plan)
    assert "access" not in repr(ShopperLogin("access-1", "refresh-1", 0))
