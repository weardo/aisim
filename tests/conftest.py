"""Shared pytest fixtures for AISim tests.

After the Kuzu migration, most domain tests need a GraphStore (even though
many don't actually query it). The `graph` fixture here returns a fresh
GraphStore backed by a temp directory that is cleaned up automatically.
"""

from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def graph():
    """Return a fresh GraphStore backed by a temp dir, cleaned up on teardown."""
    tmp = tempfile.mkdtemp(prefix="aisim_test_graph_")
    store = GraphStore(tmp)
    yield store
    try:
        store.close()
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
