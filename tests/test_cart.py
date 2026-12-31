"""Rules for filling a shopper's Kroger cart (core/cart.py), and saving their Kroger login."""

import pytest

from core.cart import CartLine, cart_line, code_from_redirect, prices_to_fill
from core.errors import GroceryError
from core.models import Item, SplitType
from core.store import StoreProduct

STATE = "a1B2c3D4e5F6g7H8"


@pytest.mark.parametrize("pasted", [
    f"http://localhost:8000/callback?code=abc123&state={STATE}",
    f"  <http://localhost:8000/callback?code=abc123&state={STATE}>  ",  # Discord's no-preview brackets
    f"`http://localhost:8000/callback?state={STATE}&code=abc123`",
    f"?code=abc123&state={STATE}",
    f"code=abc123&state={STATE}",
    f"here you go: http://localhost:8000/callback?code=abc123&state={STATE} thanks!",
    f"http://localhost:8000/callback?code=abc123&state={STATE}\n",
])
def test_the_code_and_state_come_out_of_the_pasted_address(pasted):
    assert code_from_redirect(pasted) == ("abc123", STATE)


@pytest.mark.parametrize("pasted", [
    "", "hello", "http://localhost:8000/callback", f"http://localhost:8000/callback?state={STATE}",
    "http://localhost:8000/callback?code=abc123", "http://localhost:8000/callback?code=abc123&state=short",
    f"http://localhost:8000/callback?code=a%20b%3Cscript%3E&state={STATE}",
])
def test_anything_else_explains_what_to_paste(pasted):
    with pytest.raises(GroceryError, match="copy the whole address"):
        code_from_redirect(pasted)


def test_saying_no_on_krogers_page():
    with pytest.raises(GroceryError, match="didn't allow Grocery Bot"):
        code_from_redirect(f"http://localhost:8000/callback?error=access_denied&state={STATE}")
    with pytest.raises(GroceryError, match="login didn't work"):
        code_from_redirect("http://localhost:8000/callback?error=server_error")


def item(item_id, name, price=None):
    return Item(item_id, name, price, SplitType.EVERYONE, 1, (1, 2))


def product(upc="0001", price=349, sale=None):
    return StoreProduct("p" + upc, upc, "Kroger 2% Milk", "Kroger", "1 gal", price, sale, None, "HIGH")


def test_a_cart_line_uses_the_quantity_in_the_name():
    line = cart_line(item(1, "avocados (3)"), product(price=100, sale=80))
    assert (line.quantity, line.price_cents) == (3, 240)  # the sale price, times 3


def test_a_product_without_a_barcode_cant_go_in_a_cart():
    assert cart_line(item(1, "milk"), product(upc="")) is None


def test_only_unpriced_items_get_the_store_price():
    lines = [
        CartLine(item(1, "milk"), product(price=349), 1),
        CartLine(item(2, "eggs", price=500), product(price=429), 1),  # someone already set it: keep theirs
        CartLine(item(3, "bread"), product(price=None), 1),  # the store has no price either
    ]
    assert prices_to_fill(lines) == {1: 349}


# --- Saving a person's Kroger login ---

def test_a_kroger_login_is_saved_replaced_and_deleted(storage):
    group = storage.get_or_create_group(1)
    jackson = storage.add_person(group, "Jackson", 11)
    assert storage.kroger_login(jackson.id) is None
    storage.save_kroger_login(jackson.id, "refresh-1", "2026-12-31T10:00:00Z")
    storage.save_kroger_login(jackson.id, "refresh-2", "2026-12-31T11:00:00Z")
    assert storage.kroger_login(jackson.id) == "refresh-2"
    assert storage.delete_kroger_login(jackson.id) is True
    assert storage.kroger_login(jackson.id) is None
    assert storage.delete_kroger_login(jackson.id) is False
