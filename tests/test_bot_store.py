"""/store and /find through the bot, with a fake Kroger (no internet)."""

import pytest

from conftest import SERVER_ID, FakeChat
from core.store import StoreLocation, StoreProduct
from bot.client import GroceryBot
from config import Settings
from services.store import StoreService

U_VILLAGE = StoreLocation("70500807", "QFC", "Quality Food Center - University Village", "2746 NE 45th St, Seattle, WA 98105")
WALLINGFORD = StoreLocation("70500869", "QFC", "Quality Food Center - Wallingford", "4500 Wallingford Ave N, Seattle, WA 98103")
KIRKLAND = StoreLocation("70100391", "FRED", "Fred Meyer - Fred Meyer Kirkland", "12221 120th Ave NE, Kirkland, WA 98034")


class FakeCatalog:
    def find_stores(self, zip_code, chain=None, limit=5):
        return [s for s in (U_VILLAGE, WALLINGFORD, KIRKLAND) if chain is None or s.chain == chain]

    def search(self, term, location_id=None, limit=10):
        return [
            StoreProduct("1", "", "Kroger 1% Lowfat Chocolate Milk Half Gallon", "Kroger", "1/2 gal", 309, None, "Aisle 100", "HIGH"),
            StoreProduct("2", "", "QFC 1% Lowfat Milk Half Gallon", "QFC", "1/2 gal", 289, None, "Aisle 100", "HIGH"),
            StoreProduct("3", "", "Simple Truth Natural Large Brown Eggs", "Simple Truth", "18 ct", 679, 600, "Aisle 22", None),
            StoreProduct("4", "", "Lactaid 2% Milk", "Lactaid", "96 fl oz", 699, None, "Aisle 100", "TEMPORARILY_OUT_OF_STOCK"),
        ]


def bot_with(storage, service, catalog) -> FakeChat:
    settings = Settings(discord_token="fake-token", database_path="unused.db", enable_test_commands=False)
    return FakeChat(GroceryBot(settings, service, StoreService(storage, catalog)), service)


@pytest.fixture
def shop(storage, service):
    return bot_with(storage, service, FakeCatalog())


def test_short_store_names():
    assert U_VILLAGE.short_name == "QFC - University Village"
    assert KIRKLAND.short_name == "Fred Meyer - Kirkland"


def test_pick_the_nearest_store_and_see_the_others(shop):
    reply = shop.run("store", zip="98105", chain="qfc")
    assert "Your store is now **QFC - University Village**" in reply.text and not reply.private
    assert "1. " not in reply.text and "2. **QFC - Wallingford**" in reply.text
    assert "Kirkland" not in reply.text  # only QFC


def test_pick_another_number_then_check(shop):
    shop.run("store", zip="98105", number=2)
    status = shop.run("store")
    assert "Your store is **QFC - Wallingford**" in status.text and status.private


def test_number_too_big(shop):
    reply = shop.run("store", zip="98105", chain="Fred Meyer", number=3)
    assert reply.private and "only 1 stores" in reply.text


def test_find_shows_price_sale_aisle_and_stock(shop):
    shop.run("store", zip="98105", chain="QFC")
    reply = shop.run("find", item="1% milk")
    lines = reply.text.splitlines()
    assert lines[0] == "🔎 **1% milk** at QFC - University Village:"
    assert lines[1] == "1. **QFC 1% Lowfat Milk Half Gallon** (1/2 gal): **$2.89** · Aisle 100"  # plain beats chocolate
    eggs = shop.run("find", item="eggs").text
    assert "**$6.00** on sale (usually $6.79) · Aisle 22" in eggs
    assert "⚠️ out of stock" in shop.run("find", item="lactaid").text


def test_find_before_picking_a_store(shop):
    reply = shop.run("find", item="eggs")
    assert reply.private and "Pick your store first" in reply.text


def test_without_an_app_key(storage, service):
    off = bot_with(storage, service, None)
    assert "KROGER_CLIENT_ID" in off.run("find", item="eggs").text
    assert "KROGER_CLIENT_ID" in off.run("store", zip="98105").text
    assert "No store picked yet" in off.run("store").text


def test_bot_without_stores_at_all(chat):
    assert "KROGER_CLIENT_ID" in chat.run("find", item="eggs").text


def test_unit_price_text():
    from bot.formatting import unit_price_text

    def item(size, price):
        return StoreProduct("1", "", "x", "", size, price, None, None, None)

    assert unit_price_text(item("1/2 gal", 499)) == "7.8¢/fl oz"
    assert unit_price_text(item("1 lb", 849)) == "$8.49/lb"
    assert unit_price_text(item("8 oz", 249)) == "$4.98/lb"
    assert unit_price_text(item("12 ct", 269)) == "$0.22 each"
    assert unit_price_text(item("14.06", 269)) is None


def test_find_cheapest_shows_price_per_amount(shop):
    shop.run("store", zip="98105", chain="QFC")
    reply = shop.run("find", item="cheapest eggs").text
    assert reply.startswith("🔎 **cheapest eggs** at QFC - University Village (cheapest first, by price per amount):")
    assert "**$6.00** on sale (usually $6.79) · $0.33 each · Aisle 22" in reply


class ListCatalog(FakeCatalog):
    PRICES = {"milk": 289, "eggs": 479}

    def search(self, term, location_id=None, limit=10):
        price = self.PRICES.get(term)
        return [StoreProduct(term, "", f"QFC {term.title()}", "QFC", "", price, None, "Aisle 1", "HIGH")] if price else []


def test_list_shows_a_store_estimate(storage, service):
    shop = bot_with(storage, service, ListCatalog())
    shop.run("join")
    shop.run("add", item="milk, eggs (2), unicorn steaks")
    shop.run("add", item="lactaid", price="5.00")
    assert "💡" not in shop.run("list").text  # no store picked yet
    shop.run("store", zip="98105", chain="QFC")
    assert shop.run("list").text.splitlines()[-1] == (
        "💡 About **$12.47** more at QFC - University Village for 2 unpriced items "  # 2.89 + 2 x 4.79
        "(store prices, best matches; `/find` to check). Not found: unicorn steaks."
    )


def test_no_estimate_when_everything_has_a_price(storage, service):
    shop = bot_with(storage, service, ListCatalog())
    shop.run("join")
    shop.run("store", zip="98105", chain="QFC")
    shop.run("add", item="milk", price="3.00")
    assert "💡" not in shop.run("list").text


# --- Only what the store sells can be added ---

from services.grocery import GroceryService  # noqa: E402


class SmallShelf(FakeCatalog):
    def search(self, term, location_id=None, limit=10):
        return [StoreProduct(name, "", name, "", "", 299, None, "Aisle 1", "HIGH")
                for name in ("Kroger 2% Milk", "Large Brown Eggs", "Fresh Avocado")]


@pytest.fixture
def checked(storage):
    stores = StoreService(storage, SmallShelf())
    grocery = GroceryService(storage, item_check=stores.require_sold)
    settings = Settings(discord_token="fake-token", database_path="unused.db", enable_test_commands=False)
    chat = FakeChat(GroceryBot(settings, grocery, stores), grocery)
    chat.run("join")
    return chat


def test_add_needs_a_store_first(checked):
    reply = checked.run("add", item="milk")
    assert reply.private and "Pick your store first" in reply.text


def test_add_only_what_the_store_sells(checked):
    checked.run("store", zip="98105")
    assert "Added" in checked.run("add", item="milk, avocados (2)").text
    reply = checked.run("add", item="ps5")
    assert reply.private and reply.text.startswith("QFC - University Village doesn't seem to sell **ps5**")
    names = [item.name for item in checked.service.shopping_list(checked.service.group_for_server(SERVER_ID)).items]
    assert names == ["milk", "avocados (2)"]


def test_chat_add_only_what_the_store_sells(checked):
    from tests.test_bot_chat import Room, BOT_ID

    room = Room(checked.service)
    room.bot = checked.bot
    room.bot._connection.user = room.me
    checked.run("store", zip="98105")
    assert room.say(f"<@{BOT_ID}> add a ps5").startswith("QFC - University Village doesn't seem to sell **ps5**")
    assert room.say(f"<@{BOT_ID}> add eggs").startswith("Added **eggs**")
