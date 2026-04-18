from __future__ import annotations

import os
import tempfile

import pytest

from aisim.engine.checkpoint_writer import (
    CheckpointManager,
    CheckpointWriter,
)
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_dir():
    with tempfile.TemporaryDirectory(prefix="aisim_ckpt_test_") as path:
        yield path


@pytest.fixture
def store_with_edges(tmp_dir):
    store = GraphStore.create_temp(prefix="aisim_ckpt_graph_")
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    store.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    store.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    yield store


def test_checkpoint_writer_writes_parquet(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    written_path = writer.write(store_with_edges, tick=30.0)
    assert os.path.exists(written_path)
    assert written_path.endswith(".parquet")
    # filename encodes the tick
    assert "30" in os.path.basename(written_path)


def test_checkpoint_manager_lists_checkpoints(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    writer.write(store_with_edges, tick=30.0)
    writer.write(store_with_edges, tick=60.0)
    writer.write(store_with_edges, tick=90.0)
    mgr = CheckpointManager(tmp_dir)
    ticks = mgr.list_checkpoints()
    assert ticks == [30.0, 60.0, 90.0]


def test_checkpoint_manager_nearest_before(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    for t in [30.0, 60.0, 90.0]:
        writer.write(store_with_edges, tick=t)
    mgr = CheckpointManager(tmp_dir)
    assert mgr.nearest_before(45.0) == 30.0
    assert mgr.nearest_before(60.0) == 60.0  # inclusive
    assert mgr.nearest_before(100.0) == 90.0
    assert mgr.nearest_before(10.0) is None


def test_checkpoint_load_returns_edges(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    writer.write(store_with_edges, tick=30.0)
    mgr = CheckpointManager(tmp_dir)
    edges = mgr.load(30.0)
    # 2 edges written in the fixture (TRADES_WITH 1->2, RIVALS 1->3)
    assert len(edges) == 2
    edge_types = {e["edge_type"] for e in edges}
    assert edge_types == {"TRADES_WITH", "RIVALS"}
    # Each edge record has source_eid, target_eid, edge_type, and
    # field-value properties
    trade = next(e for e in edges if e["edge_type"] == "TRADES_WITH")
    assert trade["source_eid"] == 1
    assert trade["target_eid"] == 2
    assert trade["volume"] == 500.0


def test_checkpoint_manager_load_missing_tick_returns_empty(tmp_dir):
    mgr = CheckpointManager(tmp_dir)
    assert mgr.load(30.0) == []


def test_write_pairs_edges_with_components_when_world_state_given():
    import os
    import tempfile

    from aisim.components.economy import Economy
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.ecs import WorldState
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_ckpt_pair_") as ckpt_dir:
        graph = GraphStore.create_temp(prefix="aisim_ckpt_pair_graph_")
        try:
            graph.add_entity(0, "A", "country")
            state = WorldState("ckpt_pair_test")
            eid = state.create_entity()
            state.add_component(eid, Economy(gdp=100.0, inflation=0.01,
                                             unemployment=0.04,
                                             trade_balance=0.0,
                                             debt_to_gdp=0.5))

            writer = CheckpointWriter(ckpt_dir)
            writer.write(graph, tick=42.0, world_state=state)

            files = os.listdir(ckpt_dir)
            assert any(f.startswith("checkpoint_") and f.endswith(".parquet")
                       for f in files), f"edges parquet missing: {files}"
            assert any(f.startswith("components_") and f.endswith(".parquet")
                       for f in files), f"components parquet missing: {files}"
        finally:
            graph.close()


def test_write_without_world_state_skips_components():
    import os
    import tempfile

    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_ckpt_noecs_") as ckpt_dir:
        graph = GraphStore.create_temp(prefix="aisim_ckpt_noecs_graph_")
        try:
            writer = CheckpointWriter(ckpt_dir)
            writer.write(graph, tick=0.0)  # no world_state arg

            files = os.listdir(ckpt_dir)
            assert any(f.startswith("checkpoint_") for f in files)
            assert not any(f.startswith("components_") for f in files)
        finally:
            graph.close()
