"""Kitchen units: their names, and how they convert.

Volume converts through millilitres and weight through grams, using the exact
legal definitions (1 US fluid ounce is exactly 29.5735295625 ml, 1 lb is
exactly 453.59237 g), so 3 tsp is exactly 1 tbsp and 16 oz is exactly 1 lb.
Count units (cloves, cans, bunches) never convert: 2 cans + 1 can = 3 cans,
but cans and cloves stay separate.
"""

import re
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction


class Dimension(str, Enum):
    VOLUME = "volume"  # measured in millilitres
    WEIGHT = "weight"  # measured in grams
    COUNT = "count"  # only the same unit adds up


@dataclass(frozen=True)
class Unit:
    key: str  # short canonical name, e.g. "tbsp"
    dimension: Dimension
    to_base: Fraction  # ml or g in one of these (1 for count units)
    singular: str
    plural: str
    system: str  # "us", "metric", or "" for count units

    def label(self, amount: Fraction) -> str:
        """'1 cup', '1/2 cup', but '1 1/2 cups'."""
        return self.plural if amount > 1 else self.singular


FL_OZ_ML = Fraction("29.5735295625")
OZ_G = Fraction("28.349523125")
LB_G = Fraction("453.59237")

_UNITS = [
    # key, dimension, size, singular, plural, system, other spellings
    ("tsp", Dimension.VOLUME, FL_OZ_ML / 6, "tsp", "tsp", "us", ["teaspoon", "teaspoons", "tsps", "t"]),
    ("tbsp", Dimension.VOLUME, FL_OZ_ML / 2, "tbsp", "tbsp", "us",
     ["tablespoon", "tablespoons", "tbsps", "tbs", "tbl", "tbls", "tb", "T"]),
    ("fl oz", Dimension.VOLUME, FL_OZ_ML, "fl oz", "fl oz", "us",
     ["fl. oz", "fl.oz", "fluid ounce", "fluid ounces", "fl ounce", "fl ounces"]),
    ("cup", Dimension.VOLUME, FL_OZ_ML * 8, "cup", "cups", "us", ["c"]),
    ("pint", Dimension.VOLUME, FL_OZ_ML * 16, "pint", "pints", "us", ["pt", "pts"]),
    ("quart", Dimension.VOLUME, FL_OZ_ML * 32, "quart", "quarts", "us", ["qt", "qts"]),
    ("gallon", Dimension.VOLUME, FL_OZ_ML * 128, "gallon", "gallons", "us", ["gal", "gals"]),
    ("ml", Dimension.VOLUME, Fraction(1), "ml", "ml", "metric",
     ["millilitre", "millilitres", "milliliter", "milliliters"]),
    ("l", Dimension.VOLUME, Fraction(1000), "l", "l", "metric", ["litre", "litres", "liter", "liters", "ltr"]),
    ("g", Dimension.WEIGHT, Fraction(1), "g", "g", "metric", ["gram", "grams", "gr"]),
    ("kg", Dimension.WEIGHT, Fraction(1000), "kg", "kg", "metric", ["kilogram", "kilograms", "kilo", "kilos"]),
    ("oz", Dimension.WEIGHT, OZ_G, "oz", "oz", "us", ["ounce", "ounces"]),
    ("lb", Dimension.WEIGHT, LB_G, "lb", "lb", "us", ["lbs", "pound", "pounds"]),
] + [
    (key, Dimension.COUNT, Fraction(1), key, plural, "", others)
    for key, plural, others in [
        ("clove", "cloves", []), ("can", "cans", ["tin", "tins"]), ("jar", "jars", []),
        ("package", "packages", ["pkg", "pkgs", "packet", "packets", "pack", "packs"]),
        ("bunch", "bunches", []), ("head", "heads", []), ("slice", "slices", []),
        ("stick", "sticks", []), ("sprig", "sprigs", []), ("pinch", "pinches", []),
        ("dash", "dashes", []), ("piece", "pieces", []), ("bag", "bags", []),
        ("bottle", "bottles", []), ("box", "boxes", []), ("dozen", "dozen", []),
        ("handful", "handfuls", []), ("stalk", "stalks", []), ("fillet", "fillets", []),
    ]
]

UNITS: dict[str, Unit] = {
    key: Unit(key, dimension, size, singular, plural, system)
    for key, dimension, size, singular, plural, system, _ in _UNITS
}

# Every spelling -> unit key. Lowercase, except "t" (teaspoon) and "T" (tablespoon),
# the old recipe-card convention where the capital letter is the bigger spoon.
_CASE_SENSITIVE = {"t": "tsp", "T": "tbsp"}
_SPELLINGS: dict[str, str] = {}
for _key, _dim, _size, _singular, _plural, _system, _others in _UNITS:
    for _spelling in [_key, _singular, _plural, *_others]:
        if _spelling not in _CASE_SENSITIVE:
            _SPELLINGS[_spelling.lower()] = _key

_ALL = sorted([*_SPELLINGS, *_CASE_SENSITIVE], key=len, reverse=True)  # longest first: "tbsp" before "t"
_LEADING_UNIT = re.compile(
    r"(?P<unit>" + "|".join(re.escape(spelling) for spelling in _ALL) + r")\.?(?=\s|$|\()",
    re.IGNORECASE,
)


def split_unit(text: str) -> tuple[Unit | None, str]:
    """Split a unit off the front: 'cups flour' -> (cup, 'flour'). No unit -> (None, text)."""
    match = _LEADING_UNIT.match(text)
    if match is None:
        return None, text
    spelling = match.group("unit")
    key = _CASE_SENSITIVE.get(spelling) or _SPELLINGS.get(spelling.lower())
    if key is None:  # e.g. "tB" matched case-insensitively but isn't a real spelling
        return None, text
    return UNITS[key], text[match.end():].strip()


def convert(amount: Fraction, from_unit: Unit, to_unit: Unit) -> Fraction:
    """Exact conversion between units of the same dimension."""
    if from_unit == to_unit:
        return amount
    if from_unit.dimension != to_unit.dimension or from_unit.dimension is Dimension.COUNT:
        raise ValueError(f"Can't convert {from_unit.key} to {to_unit.key}")
    return amount * from_unit.to_base / to_unit.to_base


def best_unit(base_amount: Fraction, dimension: Dimension, system: str) -> Unit:
    """A readable unit for an amount in ml or g: 750 ml -> ml, 1500 ml -> l, 6 tbsp -> cup."""
    if dimension is Dimension.VOLUME:
        if system == "metric":
            return UNITS["l"] if base_amount >= 1000 else UNITS["ml"]
        if base_amount >= UNITS["cup"].to_base / 4:
            return UNITS["cup"]
        return UNITS["tbsp"] if base_amount >= UNITS["tbsp"].to_base else UNITS["tsp"]
    if dimension is Dimension.WEIGHT:
        if system == "metric":
            return UNITS["kg"] if base_amount >= 1000 else UNITS["g"]
        return UNITS["lb"] if base_amount >= LB_G else UNITS["oz"]
    raise ValueError("Count units have no best unit")
