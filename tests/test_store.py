"""Tests for core/store.py: Kroger's JSON -> products and stores, and picking the best match."""

import pytest

from core.store import (
    StoreProduct,
    best_matches,
    chain_word,
    dollars_to_cents,
    location_from_json,
    product_from_json,
)

# Shaped like Kroger's Products API reply (with a store chosen).
MILK_JSON = {
    "productId": "0001111041700",
    "upc": "0001111041700",
    "brand": "Kroger",
    "description": "Kroger® 2% Reduced Fat Milk",
    "aisleLocations": [{"description": "DAIRY", "number": "12", "side": "L", "shelfNumber": "2"}],
    "items": [{"itemId": "0001111041700", "size": "1 gal", "price": {"regular": 3.49, "promo": 0},
               "inventory": {"stockLevel": "HIGH"}}],
}


@pytest.mark.parametrize("dollars, cents", [
    (3.49, 349), (4.35, 435), (0.29, 29), ("2.5", 250), (10, 1000),
    (0, None), (None, None), (True, None), ("abc", None), (1.005, None),  # 1.005 isn't whole cents
])
def test_dollars_to_cents(dollars, cents):
    assert dollars_to_cents(dollars) == cents


def test_a_product():
    milk = product_from_json(MILK_JSON)
    assert milk == StoreProduct("0001111041700", "0001111041700", "Kroger 2% Reduced Fat Milk", "Kroger", "1 gal",
                                349, None, "Aisle 12", "HIGH")
    assert milk.best_price_cents == 349 and not milk.out_of_stock


def test_a_sale_price_and_a_department_instead_of_an_aisle():
    data = {**MILK_JSON, "aisleLocations": [{"description": "DAIRY", "number": "0"}],
            "items": [{"size": "1 gal", "price": {"regular": 3.49, "promo": 2.99},
                       "inventory": {"stockLevel": "TEMPORARILY_OUT_OF_STOCK"}}]}
    milk = product_from_json(data)
    assert (milk.sale_cents, milk.best_price_cents, milk.aisle, milk.out_of_stock) == (299, 299, "Dairy", True)


def test_without_a_store_there_is_no_price_or_aisle():
    milk = product_from_json({"productId": "1", "description": "Milk", "items": [{"size": "1 gal"}]})
    assert (milk.price_cents, milk.aisle, milk.stock) == (None, None, None)


@pytest.mark.parametrize("junk", [None, [], {}, {"productId": ""}, "milk"])
def test_junk_is_skipped_not_a_crash(junk):
    assert product_from_json(junk) is None
    assert location_from_json(junk) is None


def test_a_location():
    store = location_from_json({
        "locationId": "70100023", "chain": "FRED MEYER", "name": "Fred Meyer - Ballard",
        "address": {"addressLine1": "915 NW 45th St", "city": "Seattle", "state": "WA", "zipCode": "98107"},
    })
    assert (store.location_id, store.chain, store.address) == ("70100023", "FRED MEYER", "915 NW 45th St, Seattle, WA 98107")


@pytest.mark.parametrize("text, word", [("Fred Meyer", "FRED"), ("freddys", "FRED"), ("QFC", "QFC"), ("safeway", None)])
def test_chain_names(text, word):
    assert chain_word(text) == word


def product(description, brand="", price=399, sale=None, stock="HIGH"):
    return StoreProduct(description, "", description, brand, "", price, sale, None, stock)


def test_best_matches_prefer_the_brand_asked_for():
    products = [product("Kroger 2% Milk", "Kroger", 349), product("Lactaid 2% Milk", "Lactaid", 499)]
    assert best_matches(products, "Lactaid 2% milk")[0].brand == "Lactaid"


def test_best_matches_keep_the_stores_order_when_anything_goes():
    products = [product("Horizon Whole Milk", price=599), product("Kroger Whole Milk", price=349),
                product("Organic Milk", price=449, sale=299)]
    assert [p.description for p in best_matches(products, "milk")] == ["Horizon Whole Milk", "Kroger Whole Milk",
                                                                       "Organic Milk"]


def test_best_matches_skip_out_of_stock_when_possible():
    products = [product("Kroger Milk", price=299, stock="TEMPORARILY_OUT_OF_STOCK"), product("Darigold Milk", price=399)]
    assert best_matches(products, "milk")[0].description == "Darigold Milk"


def test_best_matches_ignore_the_amount_in_the_name():
    products = [product("Large Eggs 12 ct"), product("Egg Noodles")]
    assert best_matches(products, "eggs (dozen)")[0].description == "Large Eggs 12 ct"


# From real Kroger replies (QFC University Village, Dec 2026).

def test_promo_equal_to_regular_is_not_a_sale():
    data = {"productId": "0001111041743", "description": "QFC 1% Lowfat Milk Half Gallon",
            "items": [{"size": "1/2 gal", "price": {"regular": 2.89, "promo": 2.89}}]}
    product = product_from_json(data)
    assert (product.price_cents, product.sale_cents) == (289, None)


def test_promo_above_regular_is_ignored():
    data = {"productId": "1", "items": [{"price": {"regular": 2.89, "promo": 3.50}}]}
    assert product_from_json(data).sale_cents is None


def _milk(description, price, stock="HIGH"):
    return StoreProduct(description, "", description, description.split()[0], "", price, None, "Aisle 100", stock)


def test_plain_milk_beats_chocolate_milk():
    products = [_milk("Kroger 1% Lowfat Chocolate Milk Half Gallon", 309),
                _milk("Darigold Ultra-Pasteurized 1% Milk", 379),
                _milk("QFC 1% Lowfat Milk Half Gallon", 289)]
    assert [p.brand for p in best_matches(products, "1% milk")] == ["Darigold", "QFC", "Kroger"]  # store order
    assert best_matches(products, "chocolate milk")[0].brand == "Kroger"  # unless you ask for it


def test_store_order_beats_cheapest():
    """Real QFC search for 'milk': the cheapest is a 16 oz bottle, which isn't what people mean."""
    products = [StoreProduct("1", "", "Simple Truth Organic 2% Reduced Fat Milk", "Simple Truth", "1/2 gal", 499, None, None, None),
                StoreProduct("2", "", "Kroger 2% Reduced Fat Milk 16 fl. oz. Bottle", "Kroger", "1 pt", 219, None, None, None)]
    assert best_matches(products, "milk")[0].size == "1/2 gal"


def test_a_price_beats_no_price():
    products = [StoreProduct("1", "", "Large Eggs", "", "24 ct", None, None, None, None),
                StoreProduct("2", "", "Large Eggs", "", "12 ct", 479, None, None, None)]
    assert best_matches(products, "eggs")[0].size == "12 ct"


def test_deli_slices_are_not_chicken_breast():
    products = [StoreProduct("1", "", "Oscar Mayer Deli Fresh Rotisserie Seasoned Chicken Breast", "Oscar Mayer", "9 oz", 399, None, None, None),
                StoreProduct("2", "", "Simple Truth Natural Boneless Skinless Chicken Breasts", "Simple Truth", "1 lb", 549, None, None, None)]
    assert best_matches(products, "chicken breast")[0].product_id == "2"


from core.store import Search, search_for, zip_code  # noqa: E402


@pytest.mark.parametrize("typed, term, cheapest", [
    ("eggs", "eggs", False),
    ("eggs (dozen)", "eggs", False),
    ("a dozen eggs", "eggs", False),
    ("some bread", "bread", False),
    ("2 lbs ground beef", "ground beef", False),
    ("a gallon of milk", "milk", False),
    ("3x red bull", "red bull", False),
    ("bag of chips", "chips", False),
    ("bananas 🍌", "bananas", False),
    ("the cheapest milk", "milk", True),
    ("cheap eggs", "eggs", True),
    ("oat milk cheapest", "oat milk", True),
    ("half and half", "half and half", False),  # a product, not an amount
    ("ben & jerry's", "ben & jerry's", False),
    ("2% milk", "2% milk", False),
    ("1% milk", "1% milk", False),
    ("1.5% milk", "1.5% milk", False),
    ("2 gallons 2% milk", "2% milk", False),
    ("jalapeño", "jalapeño", False),
    ("canned tomatoes", "canned tomatoes", False),  # "can" only as a whole word
    ("a1 sauce", "a1 sauce", False),
    ("dozen", "dozen", False),  # nothing left after trimming: keep what they typed
])
def test_search_for(typed, term, cheapest):
    assert search_for(typed) == Search(term, cheapest)


@pytest.mark.parametrize("typed, expected", [
    ("98105", "98105"), (" 98105 ", "98105"), ("98105-1234", "98105"),
    ("9810", None), ("981055", None), ("abcde", None), ("98105-12", None), ("", None),
])
def test_zip_code(typed, expected):
    assert zip_code(typed) == expected


@pytest.mark.parametrize("typed", ["fred meyer", "Fred Meyer", "FredMeyer", "fredmeyer", "fred meyers", "Freddy's", "freddys"])
def test_fred_meyer_any_way_you_write_it(typed):
    assert chain_word(typed) == "FRED"


def test_cheapest_picks_the_lowest_price_among_good_matches():
    products = [StoreProduct("1", "", "Simple Truth Organic 2% Milk", "", "1/2 gal", 499, None, None, None),
                StoreProduct("2", "", "QFC 2% Milk", "", "1/2 gal", 289, None, None, None),
                StoreProduct("3", "", "Kroger Chocolate Milk", "", "1/2 gal", 199, None, None, None),  # a flavour: no
                StoreProduct("4", "", "Darigold 2% Milk", "", "1/2 gal", 399, 249, None, None)]  # on sale: cheapest
    assert [p.product_id for p in best_matches(products, "milk", cheapest=True)] == ["4", "2", "1"]
    assert best_matches(products, "milk")[0].product_id == "1"  # without "cheapest": the store's order


from fractions import Fraction  # noqa: E402

from core.store import parse_size, unit_price  # noqa: E402


@pytest.mark.parametrize("size, expected", [  # all real Kroger sizes
    ("1 gal", (128, "volume")), ("1 gallon", (128, "volume")), ("1/2 gal", (64, "volume")), ("0.5 gal", (64, "volume")),
    ("1 pt", (16, "volume")), ("64 fl oz", (64, "volume")), ("2.5 gallons", (320, "volume")),
    ("2 l", (Fraction("67.628"), "volume")),
    ("12 cans / 12 fl oz", (144, "volume")), ("12 ct / 12 fl oz", (144, "volume")), ("24 bottles / 16.9 fl oz", (Fraction("405.6"), "volume")),
    ("1 lb", (16, "weight")), ("1.25 lb", (20, "weight")), ("2 lbr", (32, "weight")), ("14 onz", (14, "weight")),
    ("7 3/4 oz", (Fraction(31, 4), "weight")), ("9 1/4 oz", (Fraction(37, 4), "weight")),
    ("4 sticks / 16 oz", (16, "weight")), ("16 slices / 12 oz", (12, "weight")),
    ("4 sticks / 16 oz / 2 pk", (32, "weight")), ("5.3 oz., 4 pack", (Fraction("21.2"), "weight")),
    ("12 ct", (12, "count")), ("1 ea", (1, "count")), ("1 each", (1, "count")), ("12 rolls", (12, "count")),
    # unclear: no unit price rather than a wrong one
    ("14.06", None), ("8 - 14.9 fl oz", None), ("10 ct / 17.5 oz", None), ("4 ct / 5.3 oz", None),
    ("3 ct / 1 lb", None), ("net wt 32 oz (2lbs)", None), ("", None), ("12 cans/12 fl oz", None),
])
def test_parse_size(size, expected):
    assert parse_size(size) == expected


def test_unit_price_uses_the_sale_price():
    eggs = StoreProduct("1", "", "Eggs", "", "24 ct", 849, 600, None, None)
    assert unit_price(eggs) == (Fraction(25), "count")
    assert unit_price(StoreProduct("2", "", "Eggs", "", "24 ct", None, None, None, None)) is None
    assert unit_price(StoreProduct("3", "", "Eggs", "", "", 499, None, None, None)) is None


def test_cheapest_compares_per_ounce_not_per_package():
    """Real QFC prices: the 16 oz bottle is the cheapest package but the dearest milk."""
    products = [StoreProduct("pint", "", "Kroger 2% Milk 16 fl. oz. Bottle", "", "1 pt", 219, None, None, None),
                StoreProduct("half", "", "Simple Truth Organic 2% Milk Half Gallon", "", "1/2 gal", 499, None, None, None),
                StoreProduct("odd", "", "Mystery Milk", "", "14.06", 100, None, None, None)]  # unclear size: last
    assert [p.product_id for p in best_matches(products, "milk", cheapest=True)] == ["half", "pint", "odd"]


def test_cheapest_compares_the_most_common_kind():
    """Eggs sold by count beat a carton of liquid egg whites sold by volume: they aren't comparable."""
    products = [StoreProduct("whites", "", "Egg Whites", "", "16 fl oz", 299, None, None, None),
                StoreProduct("12", "", "Large Eggs", "", "12 ct", 269, None, None, None),
                StoreProduct("18", "", "Large Eggs", "", "18 ct", 399, None, None, None)]
    assert [p.product_id for p in best_matches(products, "eggs", cheapest=True)] == ["18", "12", "whites"]


@pytest.mark.parametrize("description, expected", [
    ("Kroger 80/20 Ground Beef Packs 3 LB BIG DEAL!", "Kroger 80/20 Ground Beef Packs 3 LB"),
    ("Simple Truth Chicken Breast BIG DEAL! (Limit 2 at sale price)", "Simple Truth Chicken Breast"),
    ("Kroger Salted Butter Sticks BIG DEAL!", "Kroger Salted Butter Sticks"),
    ("Big Deal Brand Pretzels", "Big Deal Brand Pretzels"),  # a brand, not the shouted shelf tag
])
def test_shelf_tags_are_dropped(description, expected):
    product = product_from_json({"productId": "1", "description": description})
    assert product.description == expected


def test_on_sale_is_its_own_wish():
    assert search_for("coffee on sale") == Search("coffee", False, True)
    assert search_for("chicken on sale") == Search("chicken", False, True)  # what chat sends for "any deals on chicken?"
    products = [StoreProduct("1", "", "Folgers Coffee", "", "", 999, None, None, None),
                StoreProduct("2", "", "Starbucks Coffee", "", "", 1299, 899, None, None)]
    assert best_matches(products, "coffee")[0].product_id == "1"
    assert best_matches(products, "coffee", on_sale=True)[0].product_id == "2"


@pytest.mark.parametrize("description, item", [
    ("Rosarita No Fat Refried Beans with Zesty Salsa", "salsa"),
    ("Quaker Instant Oatmeal with Bananas", "bananas"),
    ("Del Monte Peaches in Heavy Syrup", "syrup"),
])
def test_an_ingredient_is_not_the_product(description, item):
    products = [StoreProduct("other", "", description, "", "16 oz", 100, None, None, None),
                StoreProduct("real", "", f"Kroger {item.title()}", "", "16 oz", 299, None, None, None)]
    assert best_matches(products, item)[0].product_id == "real"
    assert best_matches(products, item, cheapest=True)[0].product_id == "real"


def test_diet_only_when_asked():
    products = [StoreProduct("diet", "", "Diet Coke Soda Bottle", "", "2 liter", 179, None, None, None),
                StoreProduct("coke", "", "Coca-Cola Original Taste Coke Soda Bottle", "", "2 liter", 299, None, None, None)]
    assert best_matches(products, "coke")[0].product_id == "coke"
    assert best_matches(products, "diet coke")[0].product_id == "diet"


from core.store import quantity  # noqa: E402


@pytest.mark.parametrize("name, count", [
    ("avocados (2)", 2), ("limes (12)", 12), ("milk", 1), ("eggs (dozen)", 1), ("spinach (1 bag)", 1),
    ("avocados (0)", 1), ("chips (100)", 1), ("7up", 1), ("2% milk", 1),
])
def test_quantity(name, count):
    assert quantity(name) == count


from core.store import sells  # noqa: E402


def _named(*descriptions):
    return [StoreProduct(str(i), "", d, "", "", 100, None, None, None) for i, d in enumerate(descriptions)]


@pytest.mark.parametrize("item, description", [
    ("milk", "Kroger 2% Milk"),
    ("avocados (2)", "Fresh Medium Ripe Avocado"),  # plural vs singular
    ("strawberries", "Fresh Strawberry Clamshell"),
    ("tomatoes", "Roma Tomato"),
    ("ben and jerry's", "Ben & Jerry's Cherry Garcia"),  # "and" is "&"
    ("crème fraîche", "Vermont Creamery Creme Fraiche"),  # accents
    ("store brand milk", "Kroger 2% Milk"),
    ("a dozen eggs", "Large Brown Eggs"),
    ("LACTAID 2% milk", "Lactaid 2% Reduced Fat Milk"),
])
def test_sells(item, description):
    assert sells(_named("Something Else", description), item).description == description


@pytest.mark.parametrize("item, descriptions", [
    ("ps5", ["PlayStation Gift Card", "Paper Plates"]),
    ("salsa", ["Refried Beans with Zesty Salsa"]),  # an ingredient isn't the product
    ("lactaid 2% milk", ["Kroger 2% Milk"]),  # every word that says what it is must match
    ("bananna", ["Fresh Bananas"]),
    ("", ["Milk"]),
])
def test_does_not_sell(item, descriptions):
    assert sells(_named(*descriptions), item) is None
