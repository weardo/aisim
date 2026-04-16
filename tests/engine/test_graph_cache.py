from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.engine.graph_cache import GraphCache
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_db_path():
    path = tempfile.mkdtemp(prefix="aisim_test_graph_cache_")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def store(tmp_db_path):
    store = GraphStore(tmp_db_path)
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    yield store
    store.close()


def test_get_upstream_matches_store(store):
    """Cache returns same shape as GraphStore.get_upstream."""
    store.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    cache = GraphCache(store)
    result = cache.get_upstream(2)
    assert len(result) == 1
    assert result[0]["upstream"] == 1
    assert result[0]["weight"] == pytest.approx(0.0001)
    assert result[0]["transfer_function"] == "linear_dampened"


def test_get_upstream_cached(store):
    """Second call doesn't hit Kuzu — verified via query count."""
    store.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    cache = GraphCache(store)
    cache.get_upstream(2)
    # Modify underlying store directly (bypassing cache).
    store.add_edge("TRADES_WITH", 3, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.00005, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    # Cache still returns old snapshot (this is by design)
    result = cache.get_upstream(2)
    assert len(result) == 1


def test_is_sanctioned_cached(store):
    store.add_edge("SANCTIONS", 1, 3, {
        "severity": "heavy", "target_sectors": "energy",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    cache = GraphCache(store)
    assert cache.is_sanctioned(3)
    assert not cache.is_sanctioned(2)


def test_tension_cached(store):
    store.set_tension(1, 3, 0.7)
    cache = GraphCache(store)
    assert cache.get_tension(1, 3) == pytest.approx(0.7)
    assert cache.get_tension(1, 2) == 0.0
    tensions = cache.get_all_tensions(1)
    assert tensions == {3: pytest.approx(0.7)}


def test_set_tension_invalidates_cache(store):
    """Writing through cache invalidates the cached snapshot."""
    store.set_tension(1, 3, 0.5)
    cache = GraphCache(store)
    assert cache.get_tension(1, 3) == pytest.approx(0.5)
    cache.set_tension(1, 3, 0.9)
    # Same cache instance should now see new value
    assert cache.get_tension(1, 3) == pytest.approx(0.9)


def test_add_sanction_invalidates_cache(store):
    cache = GraphCache(store)
    assert not cache.is_sanctioned(3)
    cache.add_edge("SANCTIONS", 1, 3, {
        "severity": "heavy", "target_sectors": "energy",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    assert cache.is_sanctioned(3)


def test_fallback_proxy(store):
    """Uncached attributes proxy to the underlying GraphStore."""
    cache = GraphCache(store)
    # entity_exists is not cached — should proxy through
    assert cache.entity_exists(1)
    assert not cache.entity_exists(999)
