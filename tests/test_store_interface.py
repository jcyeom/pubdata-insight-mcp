"""The store contract is enforced, not just documented.

``base.Store`` only earns its keep if a backend that drifts from it fails a test.
``isinstance`` against a runtime-checkable Protocol checks attribute *presence*
only, so the signature comparison below is what actually catches a mismatch.
"""
import inspect

import pytest

from pubdata_mcp.store import Store, duckdb_store

PROTOCOL_METHODS = ("load_rows", "list_tables", "table_schema", "run_query")


def _protocol_params(name: str) -> list[str]:
    """Parameter names of a protocol method, minus the bound ``self``."""
    return list(inspect.signature(getattr(Store, name)).parameters)[1:]


def test_duckdb_store_satisfies_the_protocol():
    assert isinstance(duckdb_store, Store)


@pytest.mark.parametrize("name", PROTOCOL_METHODS)
def test_signatures_match_the_protocol(name):
    """Positional names must line up: callers pass some of these by keyword."""
    impl = list(inspect.signature(getattr(duckdb_store, name)).parameters)
    assert impl == _protocol_params(name)


def test_protocol_covers_every_exported_store_function():
    """A function exported from the package but absent from Store is a gap.

    Without this, adding a fifth store function that callers depend on would
    silently leave the contract behind, and a second backend would look complete
    while missing it.
    """
    from pubdata_mcp import store

    exported = {
        name
        for name in store.__all__
        if callable(getattr(store, name)) and not isinstance(getattr(store, name), type)
    }
    assert exported == set(PROTOCOL_METHODS)


def test_connect_is_deliberately_outside_the_contract():
    """``connect`` yields a live DuckDB connection, so it stays backend-private.

    Pinned because it is a design decision, not an oversight: no production caller
    uses it (only tests, to create or seed the mart), so a new backend need not
    expose a connection object at all.
    """
    assert hasattr(duckdb_store, "connect")
    assert not hasattr(Store, "connect")
