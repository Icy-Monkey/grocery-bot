"""Checks the layer rules from the spec (section 6) and decision 0006 automatically.

Reads every .py file's import statements (without running them) and fails if
a layer imports something it must never use. New features can't quietly
break the foundation.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

# layer folder -> top-level modules it must never import
FORBIDDEN = {
    "core": {"discord", "sqlite3", "storage", "services", "bot", "config"},
    "storage": {"discord", "services", "bot"},
    "services": {"discord", "sqlite3", "bot"},
    "bot": {"sqlite3", "storage.database"},
    "ai": {"discord", "sqlite3", "storage", "services", "bot", "config"},  # outside AI models only
    "stores": {"discord", "sqlite3", "storage", "services", "bot", "config", "ai"},  # store APIs only
}


def imported_modules(path: Path) -> set[str]:
    """Every module a file imports, e.g. {'discord', 'core.money'}."""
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
        f"{path.relative_to(ROOT)} imports {module}"
        for path in sorted((ROOT / layer).rglob("*.py"))
        for module in sorted(imported_modules(path))
        if is_forbidden(module, FORBIDDEN[layer])
    ]
    assert problems == [], "Layer rule broken:\n" + "\n".join(problems)


def test_bot_contains_no_sql():
    sql_words = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ")
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "bot").rglob("*.py")
        if any(word in path.read_text() for word in sql_words)
    ]
    assert offenders == []
