"""One shopping list from every planned meal.

- The same unit everywhere is kept: 2 tbsp + 3 tbsp = 5 tbsp.
- Different units of the same kind are added exactly, then shown in a readable
  unit: 1 cup + 2 tbsp = 1 1/8 cups; 200 g + 1/2 lb = 427 g.
- Different kinds can't be added without a density, so they're listed side by
  side: 2 cups + 100 g.
- Amounts are rounded UP to what you can buy or measure: you can't buy 1 1/2
  eggs or 1 1/2 cans, so the list says 2. (Recipe pages still show exact amounts.)
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

from mealplan.core.ingredients import name_key
from mealplan.core.models import PlannedMeal
from mealplan.core.quantities import format_amount
from mealplan.core.scaling import scale_factor
from mealplan.core.units import Dimension, Unit, best_unit


@dataclass(frozen=True)
class ShoppingLine:
    key: str
    name: str  # as the first recipe wrote it
    amounts: tuple[str, ...]  # '1 1/4 cups', '2 cloves'; empty if nothing was measured
    recipes: tuple[str, ...]  # which planned recipes use it
    unmeasured: bool  # some recipe says 'to taste' or gives no amount

    @property
    def amount_text(self) -> str:
        """'1 1/4 cups + 2 cloves', 'some', or '1 cup + some'."""
        parts = list(self.amounts) + (["some"] if self.unmeasured else [])
        return " + ".join(parts)


@dataclass(frozen=True)
class ShoppingList:
    to_buy: tuple[ShoppingLine, ...]
    have: tuple[ShoppingLine, ...]  # in the pantry list: you probably have these

    @property
    def is_empty(self) -> bool:
        return not self.to_buy and not self.have


@dataclass
class _Tally:
    """Everything one ingredient adds up to, while the list is being built."""

    name: str
    measured: dict[Dimension, list[tuple[Fraction, Unit]]] = field(default_factory=dict)
    counted: dict[str, tuple[Fraction, Unit | None]] = field(default_factory=dict)  # unit key or "" -> total
    order: list[object] = field(default_factory=list)  # buckets in the order they first appeared
    recipes: list[str] = field(default_factory=list)
    unmeasured: bool = False

    def add(self, amount: Fraction | None, unit: Unit | None, recipe: str) -> None:
        if recipe not in self.recipes:
            self.recipes.append(recipe)
        if amount is None:
            self.unmeasured = True
            return
        if unit is not None and unit.dimension is not Dimension.COUNT:
            bucket: object = unit.dimension
            self.measured.setdefault(unit.dimension, []).append((amount, unit))
        else:
            bucket = unit.key if unit else ""
            total, _ = self.counted.get(bucket, (Fraction(0), unit))
            self.counted[bucket] = (total + amount, unit)
        if bucket not in self.order:
            self.order.append(bucket)

    def line(self, key: str) -> ShoppingLine:
        amounts = []
        for bucket in self.order:
            if isinstance(bucket, Dimension):
                amounts.append(_combine(self.measured[bucket]))
            else:
                total, unit = self.counted[bucket]
                amounts.append(_shop_text(total, unit))
        return ShoppingLine(key, self.name, tuple(amounts), tuple(self.recipes), self.unmeasured)


def build_shopping_list(meals: Sequence[PlannedMeal], pantry: Iterable[str] = ()) -> ShoppingList:
    """Combine the ingredients of every planned meal, scaled to each meal's servings."""
    tallies: dict[str, _Tally] = {}
    for meal in meals:
        factor = scale_factor(meal.recipe.servings, meal.servings)
        for ingredient in meal.recipe.ingredients:
            key = ingredient.key
            if not key:
                continue
            amount = ingredient.amount * factor if ingredient.amount is not None else None
            tallies.setdefault(key, _Tally(ingredient.name)).add(amount, ingredient.unit, meal.recipe.name)

    pantry_keys = {name_key(name) for name in pantry}
    lines = [tally.line(key) for key, tally in sorted(tallies.items())]
    return ShoppingList(
        to_buy=tuple(line for line in lines if line.key not in pantry_keys),
        have=tuple(line for line in lines if line.key in pantry_keys),
    )


def round_up_for_shopping(amount: Fraction, unit: Unit | None) -> Fraction:
    """Round up to something you can buy or measure."""
    if unit is None or unit.dimension is Dimension.COUNT:
        return Fraction(math.ceil(amount))  # whole eggs, whole cans
    if unit.key in ("g", "ml"):
        return Fraction(math.ceil(amount))
    if unit.key in ("kg", "l"):
        return Fraction(math.ceil(amount * 100), 100)
    if amount.denominator in (1, 2, 3, 4, 8):
        return amount
    return Fraction(math.ceil(amount * 4), 4)  # nearest quarter cup/tsp/lb, upwards


def _combine(entries: list[tuple[Fraction, Unit]]) -> str:
    """Add amounts of one kind (all volume or all weight) and pick the unit to show."""
    total_base = sum((amount * unit.to_base for amount, unit in entries), Fraction(0))
    units = {unit for _, unit in entries}
    if len(units) == 1:
        unit = entries[0][1]
    else:
        votes = Counter(unit.system for _, unit in entries)
        most = max(votes.values())
        system = next(unit.system for _, unit in entries if votes[unit.system] == most)  # ties: first seen
        unit = best_unit(total_base, entries[0][1].dimension, system)
    return _shop_text(total_base / unit.to_base, unit)


def _shop_text(amount: Fraction, unit: Unit | None) -> str:
    rounded = round_up_for_shopping(amount, unit)
    metric = unit is not None and unit.system == "metric"
    text = format_amount(rounded, decimal=metric)
    return f"{text} {unit.label(rounded)}" if unit is not None else text
