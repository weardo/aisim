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


@pytest.fixture
def store_with_entities(store):
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    return store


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


# ------------------------------------------------------------------
# Task 2: Entity Node CRUD
# ------------------------------------------------------------------


def test_add_entity(store):
    """add_entity creates a node; get_entity returns correct data."""
    store.add_entity(1, "usa", "nation")
    entity = store.get_entity(1)
    assert entity is not None
    assert entity["eid"] == 1
    assert entity["name"] == "usa"
    assert entity["entity_type"] == "nation"


def test_add_entity_duplicate_raises(store):
    """add_entity raises ValueError when eid already exists."""
    store.add_entity(1, "usa", "nation")
    with pytest.raises(ValueError, match="already exists"):
        store.add_entity(1, "usa_duplicate", "nation")


def test_entity_exists(store):
    """entity_exists returns False before add, True after."""
    assert store.entity_exists(42) is False
    store.add_entity(42, "test", "nation")
    assert store.entity_exists(42) is True


def test_get_entity_nonexistent(store):
    """get_entity returns None for an unknown eid."""
    assert store.get_entity(999) is None


def test_sync_entities_from_registry(store):
    """sync_entities bulk-creates Entity nodes from an EntityRegistry."""
    from aisim.engine.ecs import EntityRegistry

    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")
    reg.register("germany")

    store.sync_entities(reg, entity_type="nation")

    assert store.entity_exists(1)
    assert store.entity_exists(2)
    assert store.entity_exists(3)

    assert store.get_entity(1)["name"] == "usa"
    assert store.get_entity(2)["name"] == "china"
    assert store.get_entity(3)["name"] == "germany"


def test_sync_entities_idempotent(store):
    """sync_entities does not raise when run twice (skip already-existing nodes)."""
    from aisim.engine.ecs import EntityRegistry

    reg = EntityRegistry()
    reg.register("usa")

    store.sync_entities(reg)
    store.sync_entities(reg)  # should not raise
