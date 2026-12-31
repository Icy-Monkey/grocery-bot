"""Store products and locations (Kroger and its stores: Fred Meyer, QFC, Ralphs...).

Plain data and rules, no internet: stores/kroger.py fetches the JSON, this file
turns it into StoreProduct / StoreLocation and picks the best match for an item.
The JSON shapes follow Kroger's public Products and Locations APIs; anything
missing just becomes None, so an unexpected reply can't crash the bot.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction

# What people call each store -> words that appear in Kroger's "chain" field.
CHAINS = {
    "fred meyer": "FRED", "fred meyers": "FRED", "freddys": "FRED", "freddy's": "FRED", "fm": "FRED",
    "qfc": "QFC", "quality food centers": "QFC",
    "kroger": "KROGER", "ralphs": "RALPHS", "king soopers": "KING SOOPERS", "smiths": "SMITHS", "smith's": "SMITHS",
    "fry's": "FRYS", "frys": "FRYS", "dillons": "DILLONS", "harris teeter": "HARRIS TEETER", "mariano's": "MARIANO",
    "pick n save": "PICK N SAVE", "food 4 less": "FOOD 4 LESS", "city market": "CITY MARKET",
}


@dataclass(frozen=True)
class StoreLocation:
    location_id: str  # Kroger's id for one store, like "70100023"
    chain: str  # "FRED", "QFC", ... (as Kroger sends it)
    name: str  # "Fred Meyer - Ballard"
    address: str  # "915 NW 45th St, Seattle, WA 98107"

    @property
    def short_name(self) -> str:
        """The name people use: 'Quality Food Center - Wallingford' -> 'QFC - Wallingford',
        'Fred Meyer - Fred Meyer Kirkland' -> 'Fred Meyer - Kirkland'."""
        name = self.name.replace("Quality Food Center", "QFC")
        chain, dash, place = name.partition(" - ")
        if dash and place.startswith(chain + " "):
            place = place[len(chain) + 1:]
        return f"{chain}{dash}{place}"


@dataclass(frozen=True)
class StoreProduct:
    product_id: str
    upc: str  # the barcode number; what a cart needs later
    description: str  # "Kroger 2% Reduced Fat Milk"
    brand: str
    size: str  # "1 gal"
    price_cents: int | None  # regular price at the chosen store (None without a store, or if unknown)
    sale_cents: int | None  # the sale price, if it's on sale
    aisle: str | None  # "Aisle 12", or a department like "Dairy"
    stock: str | None  # "HIGH", "LOW" or "TEMPORARILY_OUT_OF_STOCK"

    @property
    def best_price_cents(self) -> int | None:
        """What you'd pay today: the sale price if it's lower."""
        if self.sale_cents is not None and (self.price_cents is None or self.sale_cents < self.price_cents):
            return self.sale_cents
        return self.price_cents

    @property
    def out_of_stock(self) -> bool:
        return (self.stock or "").upper().startswith("TEMPORARILY_OUT")


MAX_PRICE_CENTS = 1_000_000  # $10,000: anything above is a mistake in the data, not a grocery


def dollars_to_cents(value: object) -> int | None:
    """Kroger sends prices as dollars (3.49). Decimal keeps it exact: int(4.35 * 100) would give 434.
    None for anything that isn't a sensible price: 0 (Kroger's "no sale price"), negative, NaN, infinite, huge."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        cents = Decimal(str(value).strip()) * 100
        if not cents.is_finite() or cents <= 0 or cents > MAX_PRICE_CENTS or cents != cents.to_integral_value():
            return None
    except InvalidOperation:
        return None
    return int(cents)


# Kroger's JSON is read defensively: a field of the wrong type is treated as missing, never a crash.

def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


def _text(value: object) -> str:
    """Text fields: strings and plain numbers only ('[{}]' is not a product name)."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()


def _id(value: object) -> str | None:
    text = _text(value)
    return text if text and isinstance(value, (str, int)) else None


def location_from_json(data: object) -> StoreLocation | None:
    """One store from the Locations API."""
    data = _dict(data)
    location_id = _id(data.get("locationId"))
    if location_id is None:
        return None
    address = _dict(data.get("address"))
    place = " ".join(part for part in (_text(address.get("state")), _text(address.get("zipCode"))) if part)
    full = ", ".join(part for part in (_text(address.get("addressLine1")), _text(address.get("city")), place) if part)
    return StoreLocation(location_id, _text(data.get("chain")), _text(data.get("name")), full)


def product_from_json(data: object) -> StoreProduct | None:
    """One product from the Products API. Price, aisle and stock only come when a store was given."""
    data = _dict(data)
    product_id = _id(data.get("productId"))
    if product_id is None:
        return None
    item = _dict((_list(data.get("items")) or [{}])[0])
    price = _dict(item.get("price"))
    regular, promo = dollars_to_cents(price.get("regular")), dollars_to_cents(price.get("promo"))
    if regular is not None and promo is not None and promo >= regular:
        promo = None  # Kroger repeats the regular price as "promo" when there's no sale
    stock = _text(_dict(item.get("inventory")).get("stockLevel")) or None
    return StoreProduct(
        product_id=product_id,
        upc=_text(data.get("upc")),
        description=_without_ads(_plain(_text(data.get("description")))),
        brand=_plain(_text(data.get("brand"))),
        size=_text(item.get("size")),
        price_cents=regular,
        sale_cents=promo,
        aisle=_aisle(_list(data.get("aisleLocations"))),
        stock=stock,
    )


def _aisle(locations: list) -> str | None:
    first = _dict(locations[0]) if locations else {}
    number = _text(first.get("number"))
    description = _text(first.get("description"))
    if number and number != "0":
        return f"Aisle {number}"
    return description.title() or None


# Shelf tags are shouted in capitals ("BIG DEAL!"), so a brand called "Big Deal" stays.
_ADS = re.compile(r"\s*(?:\bBIG DEAL!?|\((?i:limit|while supplies)[^)]*\)|\bNEW!)")


def _without_ads(text: str) -> str:
    """Drop shelf-tag words from names: 'Ground Beef 3 LB BIG DEAL! (Limit 2 at sale price)' -> 'Ground Beef 3 LB'."""
    return " ".join(_ADS.sub(" ", text).split()) or text


def _plain(text: str) -> str:
    """Drop trademark signs: 'Kroger® Milk' -> 'Kroger Milk'."""
    return " ".join(re.sub(r"[®™©]", "", text).split())


_CHAINS_SQUASHED = {name.replace(" ", "").replace("'", ""): word for name, word in CHAINS.items()}


def chain_word(text: str) -> str | None:
    """'fred meyer' (or 'FredMeyer') -> 'FRED', 'QFC' -> 'QFC'; None if it isn't a store we know."""
    return _CHAINS_SQUASHED.get(re.sub(r"[\s']", "", text.lower()))


ZIP_CODE = re.compile(r"^(\d{5})(?:-\d{4})?$")


def zip_code(text: str) -> str | None:
    """'98105' or '98105-1234' -> '98105'; None if it isn't a US zip code."""
    match = ZIP_CODE.match(text.strip())
    return match.group(1) if match else None


MAX_SEARCH_LENGTH = 80  # longer than any real product name; keeps replies short

# Words that say how much or which one, not what: "a dozen eggs", "some bread", "2 lbs ground beef".
_FILLER = re.compile(
    r"^(?:(?:a|an|the|some|any|few|couple|of|dozen|half|pack|packs|bag|bags|box|boxes|bottle|bottles|can|cans|"
    r"jar|jars|carton|cartons|loaf|loaves|bunch|\d+(?:\.\d+)?(?![\d.]*%)|\d*x|lbs?|pounds?|oz|ounces?|kg|g|gallons?|gal|"
    r"liters?|ct|count)\b\s*)+",
    re.I,
)
_CHEAPEST = re.compile(r"\b(?:cheapest|cheaper|cheap|least\s+expensive|lowest\s+price|budget)\b", re.I)
_ON_SALE = re.compile(r"\b(?:on\s+sale|deals?|discounted|specials?)\b", re.I)


# --- Unit prices: "$4.99 for 1/2 gal" is cheaper than "$2.19 for 1 pt" ---

# Each unit -> (what it measures, how many base units: fl oz for volume, oz for weight, 1 for count)
_UNITS = {
    "fl oz": ("volume", Fraction(1)), "gal": ("volume", Fraction(128)), "gallon": ("volume", Fraction(128)),
    "qt": ("volume", Fraction(32)), "quart": ("volume", Fraction(32)), "pt": ("volume", Fraction(16)),
    "pint": ("volume", Fraction(16)), "l": ("volume", Fraction("33.814")), "liter": ("volume", Fraction("33.814")),
    "litre": ("volume", Fraction("33.814")), "ml": ("volume", Fraction("0.033814")),
    "oz": ("weight", Fraction(1)), "lb": ("weight", Fraction(16)), "pound": ("weight", Fraction(16)),
    "kg": ("weight", Fraction("35.274")), "g": ("weight", Fraction("0.035274")),
    "ct": ("count", Fraction(1)), "count": ("count", Fraction(1)), "ea": ("count", Fraction(1)),
    "each": ("count", Fraction(1)), "roll": ("count", Fraction(1)),
}
_SPELLINGS = [(r"\bonz\b", "oz"), (r"\bounces?\b", "oz"), (r"\blbr\b", "lb"), (r"\blbs\b", "lb"), (r"\bpounds\b", "pound"),
              (r"\bfl\.?\s*oz\b", "fl oz"), (r"\bgallons\b", "gallon"), (r"\bliters\b", "liter"), (r"\brolls\b", "roll"),
              (r"\bquarts\b", "quart"), (r"\bpints\b", "pint")]
_PACKS = {"can", "cans", "bottle", "bottles", "pk", "pack", "packs"}  # "12 cans / 12 fl oz": 12 of 12 oz each
_COUNTS = {"ct", "count"}  # "12 ct": 12 items; with a size it's ambiguous (see parse_size)
_PIECES = {"stick", "sticks", "slice", "slices"}  # "4 sticks / 16 oz": 16 oz cut into 4
_NUMBER = r"\d+(?:\.\d+)?(?:\s+\d+/\d+)?|\d+/\d+"
_AMOUNT = re.compile(rf"^({_NUMBER})\s*([a-z][a-z ]*?)\.?$")


def _number(text: str) -> Fraction:
    """'1/2' -> 1/2, '7 3/4' -> 31/4, '5.3' -> 53/10."""
    return sum((Fraction(part) for part in text.split()), Fraction(0))


def parse_size(size: str) -> tuple[Fraction, str] | None:
    """How much is in the package, in base units (fl oz, oz, or items):
    '1/2 gal' -> (64, 'volume'); '12 cans / 12 fl oz' -> (144, 'volume'); '4 sticks / 16 oz' -> (16, 'weight');
    '12 ct' -> (12, 'count'). None when it's unclear, because a wrong unit price is worse than none:
    '14.06' (no unit), '8 - 14.9 fl oz', and '10 ct / 17.5 oz' (Kroger writes both "10 tortillas, 17.5 oz in all"
    and "4 yogurts of 5.3 oz each" this way)."""
    text = size.lower().strip()
    for pattern, spelling in _SPELLINGS:
        text = re.sub(pattern, spelling, text)
    parts = []
    for piece in re.split(r"\s+/\s*|\s*/\s+|,", text):  # "12 cans / 12 fl oz", but "1/2 gal" is a fraction
        if piece.strip():
            match = _AMOUNT.match(piece.strip())
            if not match:
                return None
            parts.append((_number(match.group(1)), match.group(2).strip()))
    measures = [(amount, unit) for amount, unit in parts if unit in _UNITS and _UNITS[unit][0] != "count"]
    if len(measures) > 1:
        return None
    if measures:
        amount, unit = measures[0]
        kind, base = _UNITS[unit]
        total = amount * base
        for amount, unit in parts:
            if (amount, unit) == measures[0] or unit in _PIECES:
                continue
            if unit in _PACKS or (unit in _COUNTS and kind == "volume"):
                total *= amount  # "12 cans / 12 fl oz", "12 ct / 12 fl oz" (drinks are always per can)
            else:
                return None  # "10 ct / 17.5 oz": in all, or each? Don't guess.
        return total, kind
    if not parts or any(unit not in _UNITS and unit not in _PACKS for _, unit in parts):
        return None
    count = Fraction(1)
    for amount, _ in parts:
        count *= amount
    return count, "count"


def unit_price(product: "StoreProduct") -> tuple[Fraction, str] | None:
    """Cents per base unit (per fl oz, per oz, or each), and which kind; None without a price or a clear size."""
    size = parse_size(product.size) if product.size else None
    price = product.best_price_cents
    if size is None or price is None or size[0] <= 0:
        return None
    return Fraction(price) / size[0], size[1]


_ANY_BRAND = re.compile(r"\b(?:store|generic|any|whatever|no[\s-]?name)\s+(?:brand|kind|type)\b", re.I)


@dataclass(frozen=True)
class Search:
    term: str  # what to ask the store for: "eggs"
    cheapest: bool  # they asked for the cheapest one
    on_sale: bool = False  # they asked what's on sale: sale items first


def search_for(item: str) -> Search:
    """What to search for, from a list item or a question:
    'eggs (dozen)' -> eggs; 'a dozen eggs' -> eggs; 'the cheapest milk' -> milk (cheapest first);
    'bananas 🍌' -> bananas. Keeps the words that say what it is: 'half and half' stays."""
    text = re.sub(r"\([^)]*\)", " ", item)  # list amounts: "milk (2 gallons)"
    text = re.sub(r"[^\w\s%&'.-]", " ", text)  # emoji and symbols
    cheapest = bool(_CHEAPEST.search(text))
    on_sale = bool(_ON_SALE.search(text))
    text = _ON_SALE.sub(" ", _CHEAPEST.sub(" ", text))
    text = _ANY_BRAND.sub(" ", text)  # "store brand milk" searches for milk
    text = " ".join(text.split())
    trimmed = _FILLER.sub("", text).strip()
    if len(trimmed) >= 3 and trimmed.lower() not in ("and half",):  # "half and half" is a product
        text = trimmed
    return Search(text, cheapest, on_sale)


# Words that make a product a different kind of thing: "1% milk" shouldn't pick chocolate milk,
# and "chicken breast" shouldn't pick deli slices.
_FLAVOURS = {"chocolate", "strawberry", "vanilla", "banana", "coffee", "flavored", "flavoured", "caramel", "mocha",
             "deli", "lunchmeat", "diet", "zero sugar", "sugar free", "decaf", "caffeine free"}


# Words that don't say what a product is: "ben and jerry's" is "Ben & Jerry's", "store brand milk" is milk.
_NOT_PRODUCT_WORDS = {"and", "or", "of", "the", "with", "for", "&", "n", "store", "brand", "generic", "kind", "type",
                      "any", "regular", "normal", "plain", "some"}


def _stems(word: str) -> set[str]:
    """'avocados' -> also 'avocado'; 'berries' -> 'berry'; 'tomatoes' -> 'tomato'."""
    forms = {word}
    if word.endswith("ies") and len(word) > 4:
        forms.add(word[:-3] + "y")
    if word.endswith("es") and len(word) > 3:
        forms.add(word[:-2])
    if word.endswith("s") and len(word) > 3:
        forms.add(word[:-1])
    return forms


def _plain_letters(text: str) -> str:
    """'Crème Fraîche' -> 'creme fraiche': Kroger's names often skip accents, people often type them."""
    return "".join(char for char in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(char))


def _main_text(product: StoreProduct) -> str:
    """Brand and name, up to 'with'/'in': 'Refried Beans with Zesty Salsa' is beans, not salsa."""
    text = _plain_letters(f"{product.brand} {product.description}")
    return re.split(r"\s(?:with|in|made\s+with|topped\s+with)\s", text)[0]


def sells(products: list[StoreProduct], item: str) -> StoreProduct | None:
    """The first product that really is the item (every word that says what it is appears in its name),
    or None: then the store doesn't have it. 'ps5' at a grocery store -> None."""
    words = [word for word in re.findall(r"[\w%'&]+", _plain_letters(search_for(item).term))
             if word not in _NOT_PRODUCT_WORDS and len(word) > 1]
    if not words:
        return None
    for product in products:
        text = _main_text(product)
        if all(any(form in text for form in _stems(word)) for word in words):
            return product
    return None


def best_matches(
    products: list[StoreProduct], item: str, limit: int = 3, cheapest: bool = False, on_sale: bool = False
) -> list[StoreProduct]:
    """The products most like what's on the list: all of the item's words in the description first,
    then no flavour you didn't ask for, then in stock, then with a price, then the store's own order.
    'Lactaid 2% milk' prefers Lactaid. Not "cheapest first": that picks 16 oz bottles of milk and
    90-second rice pouches, while the store's order puts the usual product first (checked on real searches).
    With cheapest=True (they asked for "the cheapest milk"), the lowest price wins among good matches;
    with on_sale=True ("is the coffee on sale?"), products on sale come first."""
    words = [word for word in re.findall(r"[\w%']+", re.sub(r"\([^)]*\)", " ", item.lower())) if len(word) > 1]

    # For "cheapest": compare price per fl oz / oz / item, in whichever kind most products are sold by.
    units = {product.product_id: unit_price(product) for product in products} if cheapest else {}
    kinds = [unit[1] for unit in units.values() if unit]
    common_kind = max(set(kinds), key=kinds.count) if kinds else None

    def score(numbered: tuple[int, StoreProduct]) -> tuple:
        store_order, product = numbered
        text = f"{product.brand} {product.description}".lower()
        # "Refried Beans with Zesty Salsa" isn't salsa: only the part before "with"/"in" says what it is.
        main = re.split(r"\s(?:with|in|made\s+with|topped\s+with)\s", text)[0]
        found = sum(1 for word in words if word in main)
        flavoured = any(flavour in text and flavour not in words for flavour in _FLAVOURS)
        price = product.best_price_cents
        by_price: tuple = ()
        if cheapest:
            unit = units.get(product.product_id)
            comparable = unit is not None and unit[1] == common_kind
            by_price = (not comparable, unit[0] if comparable else Fraction(price or 0))
        not_on_sale = on_sale and price == product.price_cents  # best price is the regular one
        return (-found, flavoured, product.out_of_stock, not_on_sale, price is None, *by_price, store_order)

    return [product for _, product in sorted(enumerate(products), key=score)][:limit]


def quantity(item_name: str) -> int:
    """How many to buy, from the list's name: 'avocados (2)' -> 2. 'eggs (dozen)' or 'spinach (1 bag)' -> 1:
    the store's product already is that amount. Capped at 99 so a typo can't make a silly estimate."""
    match = re.search(r"\((\d{1,2})\)\s*$", item_name)
    return int(match.group(1)) if match and int(match.group(1)) > 0 else 1
