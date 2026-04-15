from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_db_path():
    path = tempfile.mkdtemp(prefix="aisim_test_kuzu_")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def store(tmp_db_path):
    return GraphStore(tmp_db_path)


def test_schema_created(store):
    """All node and edge tables exist after init."""
    tables = store.list_tables()
    assert "Entity" in tables
    assert "TRADES_WITH" in tables
    assert "ALLIED_WITH" in tables
    assert "RIVALS" in tables
    assert "SANCTIONS" in tables
    assert "SUPPLIES" in tables
    assert "CULTURAL_TIES" in tables
    assert "INFLUENCES" in tables
    assert "BORDERS" in tables
