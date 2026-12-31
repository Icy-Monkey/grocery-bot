"""Recipes as plain text: reading pasted text, and writing a recipe out to share.

Pasting works with text copied from a website or a notes app, with or without
'Ingredients' / 'Instructions' headings. The result is only a draft: the form
shows it so a person checks it before it's saved.

recipe_to_text writes the other way, in a format the paste box reads back
exactly (tests/test_share_text.py checks that on hundreds of random recipes).
"""

import re
from dataclasses import dataclass, field

from mealplan.core.errors import MealPlanError
from mealplan.core.models import Recipe
from mealplan.core.quantities import parse_leading

MAX_TEXT = 20_000

_INGREDIENTS_HEADING = re.compile(r"^(?:#+\s*)?ingredients?\s*:?$", re.IGNORECASE)
_STEPS_HEADING = re.compile(
    r"^(?:#+\s*)?(?:instructions|directions|method|steps|preparation|how to make it)\s*:?$", re.IGNORECASE
)
_SERVINGS = re.compile(
    r"^(?:serves|servings|makes|yield|yields)\s*:?\s*(?P<a>\d+)|^(?P<b>\d+)\s+servings?\b", re.IGNORECASE
)
_SOURCE = re.compile(r"^(?:source|from|adapted from)\s*:\s*(?P<source>.+)$|^(?P<url>https?://\S+)$", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-*•▢☐□◦‣])\s+")
_STEP_NUMBER = re.compile(r"^\s*(?:step\s*)?\d+\s*[.):]\s*", re.IGNORECASE)


@dataclass
class RecipeDraft:
    name: str = ""
    servings: int | None = None
    ingredient_lines: list[str] = field(default_factory=list)
    steps: str = ""
    source: str = ""


def parse_recipe_text(text: str) -> RecipeDraft:
    if len(text) > MAX_TEXT:
        raise MealPlanError(f"That's a lot of text. Paste at most {MAX_TEXT:,} characters.")
    draft = RecipeDraft()
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if (match := _SERVINGS.match(line)) is not None and draft.servings is None:
            draft.servings = int(match.group("a") or match.group("b"))
            continue
        if (match := _SOURCE.match(line)) is not None and not draft.source:
            draft.source = (match.group("source") or match.group("url")).strip()
            continue
        lines.append(line)

    # The title is the first line with words in it.
    while lines and not lines[0]:
        lines.pop(0)
    if not lines:
        raise MealPlanError("Paste a recipe: a title, the ingredients, then the steps.")
    draft.name = lines.pop(0).lstrip("#").strip()[:100]

    if any(_INGREDIENTS_HEADING.match(line) for line in lines):
        intro, ingredients, steps = _split_by_headings(lines)
    else:
        intro, ingredients, steps = _split_by_blocks(lines)
    # "For the sauce:" lines are kept: the app shows them as headings and never buys them.
    draft.ingredient_lines = [_BULLET.sub("", line).strip() for line in ingredients if line]
    step_lines = [_STEP_NUMBER.sub("", _BULLET.sub("", line)) for line in steps]
    draft.steps = "\n".join(_tidy_paragraphs(intro + ([""] if intro and step_lines else []) + step_lines))
    return draft


def _split_by_headings(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    intro: list[str] = []
    ingredients: list[str] = []
    steps: list[str] = []
    section = intro
    for line in lines:
        if _INGREDIENTS_HEADING.match(line):
            section = ingredients
        elif _STEPS_HEADING.match(line):
            section = steps
        else:
            section.append(line)
    return intro, ingredients, steps


def _split_by_blocks(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    """No headings: the first paragraph that mostly starts with amounts is the ingredients."""
    blocks: list[list[str]] = [[]]
    for line in lines:
        if line:
            blocks[-1].append(line)
        elif blocks[-1]:
            blocks.append([])
    blocks = [block for block in blocks if block]
    for index, block in enumerate(blocks):
        looks_like_ingredients = sum(1 for line in block if _starts_like_ingredient(line))
        if looks_like_ingredients * 2 >= len(block):
            intro = [line for earlier in blocks[:index] for line in earlier + [""]]
            steps = [line for later in blocks[index + 1 :] for line in later + [""]]
            return intro, block, steps
    return [], [], [line for block in blocks for line in block + [""]]


def _starts_like_ingredient(line: str) -> bool:
    try:
        return bool(_BULLET.match(line)) or parse_leading(line).amount is not None
    except MealPlanError:  # "1/0 ..." in some paragraph shouldn't stop the whole import
        return False


def _tidy_paragraphs(lines: list[str]) -> list[str]:
    """No blank lines at either end, and never two in a row."""
    tidy: list[str] = []
    for line in lines:
        if line or (tidy and tidy[-1]):
            tidy.append(line)
    while tidy and not tidy[-1]:
        tidy.pop()
    return tidy


def tidy_steps(steps: str) -> str:
    """Steps the way pasting keeps them: no indentation, no spaces at line ends,
    at most one blank line in a row, none at either end."""
    return "\n".join(_tidy_paragraphs([line.strip() for line in steps.splitlines()]))


def recipe_to_text(recipe: Recipe) -> str:
    """The recipe as plain text (Markdown) that parse_recipe_text reads back the same.

    For sharing: a friend pastes it into their own planner. Every line gets a
    prefix the parser removes again ('# ', '- ', '1. '), so no line can be read
    as something else: an ingredient called 'Method' stays an ingredient
    instead of starting the steps, and a step that's only a web address doesn't
    become the source. Steps come back tidied (see tidy_steps).
    """
    lines = [f"# {recipe.name}", f"Serves {recipe.servings}"]
    if recipe.source:
        lines.append(f"Source: {recipe.source}")
    lines += ["", "## Ingredients", *(f"- {line}" for line in recipe.ingredient_lines)]
    steps = tidy_steps(recipe.steps)
    if steps:
        lines += ["", "## Steps"]
        number = 0
        for line in steps.split("\n"):
            if line:
                number += 1
                line = f"{number}. {line}"
            lines.append(line)
    return "\n".join(lines) + "\n"
