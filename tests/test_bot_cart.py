"""/kroger link, /kroger finish, /kroger unlink and /cart through the bot (fake Kroger, no internet)."""

import pytest

from conftest import SAM, FakeChat
from bot.client import GroceryBot
from config import Settings
from services.cart import CartService
from services.store import StoreService
from test_service_cart import QFC, REDIRECT, FakeKroger


@pytest.fixture
def kroger():
    return FakeKroger()


@pytest.fixture
def shop(storage, service, kroger):
    settings = Settings(discord_token="fake-token", database_path="unused.db", enable_test_commands=False)
    stores = StoreService(storage, kroger)
    bot = GroceryBot(settings, service, stores, CartService(storage, stores, kroger, REDIRECT))
    chat = FakeChat(bot, service)
    chat.run("join")
    storage.set_store(service.group_for_server(chat.interaction().guild_id), QFC)
    return chat


def link(shop, user=None):
    options = {"user": user} if user else {}
    reply = shop.run("kroger link", **options)
    state = reply.text.split("state=")[1].split(")")[0]
    return shop.run("kroger finish", url=f"{REDIRECT}?code=good-code&state={state}", **options)


def test_the_link_is_private_and_explains_the_steps(shop):
    reply = shop.run("kroger link")
    assert reply.private
    assert "[Log in to Kroger](https://kroger.test/authorize?state=" in reply.text
    assert "can't order, pay, or see your card" in reply.text
    assert "`/kroger finish`" in reply.text


def test_finish_links_the_account(shop):
    reply = link(shop)
    assert reply.private
    assert reply.text == "✅ Your Kroger account is linked. Run `/cart` to put the list in your Kroger cart."


def test_a_wrong_paste_says_what_to_copy(shop):
    reply = shop.run("kroger finish", url="I logged in!")
    assert reply.private and "copy the whole address" in reply.text


def test_cart_fills_the_cart_and_says_what_to_do_next(shop, kroger):
    link(shop)
    shop.run("add", item="milk, avocados (3)")
    reply = shop.run("cart")
    assert not reply.private  # the group sees it: their things are in the cart
    lines = reply.text.splitlines()
    assert lines[0] == "🛒 Put 2 items in your Kroger cart for QFC - University Village (about **$7.99**):"
    assert lines[1] == "• milk → Kroger 2% Milk: $3.49"
    assert lines[2] == "• avocados (3) → 3 × Hass Avocado: $4.50"
    assert lines[3] == "💲 Gave 2 items the store price. If anything rings up differently, fix it with `/price` before `/paid`."
    assert "the bot never pays" in lines[4]
    assert kroger.cart == [("0001", 1), ("0003", 3)]


def test_cart_before_linking(shop):
    shop.run("add", item="milk")
    reply = shop.run("cart")
    assert reply.private and "Link your Kroger account first with `/kroger link`" in reply.text


def test_everyone_fills_their_own_cart(shop):
    shop.run("join", user=SAM)
    link(shop)
    shop.run("add", item="milk")
    reply = shop.run("cart", user=SAM)  # Sam hasn't linked: Jackson's login is not used
    assert "Link your Kroger account first" in reply.text


def test_unlink(shop):
    link(shop)
    assert "forgot your Kroger login" in shop.run("kroger unlink").text
    assert "wasn't linked" in shop.run("kroger unlink").text


def test_without_a_kroger_key(storage, service):
    settings = Settings(discord_token="fake-token", database_path="unused.db", enable_test_commands=False)
    chat = FakeChat(GroceryBot(settings, service), service)
    chat.run("join")
    reply = chat.run("kroger link")
    assert reply.private and "isn't set up" in reply.text
