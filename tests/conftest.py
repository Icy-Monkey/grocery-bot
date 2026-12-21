"""Shared test setup. pytest finds this file automatically.

A fixture is a setup function: any test that names it as a parameter gets
a fresh copy of what it returns.
"""

import pytest

from storage.store import Storage


@pytest.fixture
def db_path(tmp_path):
    """A database file in a temporary folder, never the real one."""
    return tmp_path / "test.db"


@pytest.fixture
def storage(db_path):
    """A Storage connected to a brand-new, fully migrated test database."""
    store = Storage.open(db_path)
    yield store
    store.close()
