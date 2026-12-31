"""Checks the layer rules in CLAUDE.md automatically.

Reads every .py file's imports (without running them) and fails if a layer
imports something it must never use. New features can't quietly break the
foundation.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "mealplan"

# layer folder -> modules it must never import
FORBIDDEN = {
    "core": {"sqlite3", "http", "urllib", "socket", "mealplan.storage", "mealplan.services", "mealplan.web"},
    "storage": {"http", "urllib", "mealplan.services", "mealplan.web"},
    "services": {"sqlite3", "http", "urllib", "mealplan.web"},
    "web": {"sqlite3", "mealplan.storage"},
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def is_forbidden(module: str, forbidden: set[str]) -> bool:
    return any(module == banned or module.startswith(banned + ".") for banned in forbidden)


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_imports_only_what_it_may(layer):
    problems = [
        f"{path.relative_to(PACKAGE.parent)} imports {module}"
        for path in sorted((PACKAGE / layer).rglob("*.py"))
        for module in sorted(imported_modules(path))
        if is_forbidden(module, FORBIDDEN[layer])
    ]
    assert problems == [], "Layer rule broken:\n" + "\n".join(problems)


def test_web_contains_no_sql():
    words = ("SELECT ", "INSERT ", "UPDATE ", "DELETE FROM")
    offenders = [str(p.relative_to(PACKAGE.parent)) for p in (PACKAGE / "web").rglob("*.py") if any(w in p.read_text() for w in words)]
    assert offenders == []


def test_every_layer_exists():
    assert all((PACKAGE / layer / "__init__.py").exists() for layer in FORBIDDEN)
