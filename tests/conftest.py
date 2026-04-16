"""Shared pytest fixtures for AISim tests.

After the Kuzu migration, most domain tests need a GraphStore (even though
many don't actually query it). The `graph` fixture here returns a fresh
GraphStore backed by a self-managing TemporaryDirectory that is cleaned up
automatically on fixture teardown AND on process exit (via Python's
weakref.finalize registered inside TemporaryDirectory).
"""

from __future__ import annotations

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def graph():
    """Return a fresh GraphStore backed by a self-cleaning temp dir."""
    store = GraphStore.create_temp(prefix="aisim_test_graph_")
    yield store
    try:
        store.close()
    except Exception:
        pass
