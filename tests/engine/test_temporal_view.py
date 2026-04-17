from __future__ import annotations

import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_ckpt_dir():
    with tempfile.TemporaryDirectory(prefix="aisim_temporal_ckpt_") as path:
        yield path


@pytest.fixture
def live_graph():
    g = GraphStore.create_temp(prefix="aisim_temporal_live_")
    g.add_entity(1, "usa", "nation")
    g.add_entity(2, "china", "nation")
    yield g
    try:
        g.close()
    except Exception:
        pass


def test_state_at_no_checkpoint_returns_empty_edges(
    live_graph, tmp_ckpt_dir,
):
    """With no checkpoint + no mutations, state_at returns a graph with
    entities but no edges."""
    view = live_graph.state_at(tick=30.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        # Entities present
        assert view.entity_exists(1)
        assert view.entity_exists(2)
        # No edges
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN COUNT(r)"
        )
        assert result.get_next()[0] == 0
    finally:
        view.close()


def test_state_at_reconstructs_from_checkpoint(live_graph, tmp_ckpt_dir):
    """Writes a checkpoint at tick 10, then verifies state_at(10) has the
    edges from the checkpoint."""
    from aisim.engine.checkpoint_writer import CheckpointWriter

    # Add an edge at tick 5, checkpoint at tick 10
    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)

    view = live_graph.state_at(tick=10.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "RETURN a.eid, b.eid, r.volume"
        )
        assert result.has_next()
        row = result.get_next()
        assert row[0] == 1
        assert row[1] == 2
        assert row[2] == 100.0
    finally:
        view.close()


def test_state_at_replays_mutations_after_checkpoint(
    live_graph, tmp_ckpt_dir,
):
    """Checkpoint at tick 10 with volume=100. Mutate at tick 15 to 80.
    state_at(20) should see the post-mutation value."""
    from aisim.engine.checkpoint_writer import CheckpointWriter

    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)
    live_graph.update_edge(
        "TRADES_WITH", 1, 2, {"volume": 80.0, "updated_tick": 15.0},
        tick=15.0,
    )

    view = live_graph.state_at(tick=20.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN r.volume"
        )
        assert result.get_next()[0] == 80.0
    finally:
        view.close()


def test_state_at_before_mutation_sees_pre_value(
    live_graph, tmp_ckpt_dir,
):
    """Checkpoint at tick 10 with volume=100. Mutation at tick 15 to 80.
    state_at(12) should still see volume=100 (mutation at 15 > 12).
    """
    from aisim.engine.checkpoint_writer import CheckpointWriter

    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)
    live_graph.update_edge(
        "TRADES_WITH", 1, 2, {"volume": 80.0, "updated_tick": 15.0},
        tick=15.0,
    )

    view = live_graph.state_at(tick=12.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN r.volume"
        )
        assert result.get_next()[0] == 100.0
    finally:
        view.close()


def test_build_temporal_view_writes_to_dest_dir_when_given():
    import os
    import tempfile

    from aisim.engine.graph_store import GraphStore
    from aisim.engine.temporal_view import build_temporal_view

    source = GraphStore.create_temp(prefix="aisim_tv_src_")
    try:
        source.add_entity(0, "A", "country")
        source.add_entity(1, "B", "country")
        source.add_edge("TRADES_WITH", 0, 1,
                        {"volume": 100.0, "tariff_rate": 0.0,
                         "dependency_score": 0.5, "weight": 0.5,
                         "transfer_fn": "linear", "sectors": "",
                         "created_tick": 0.0, "updated_tick": 0.0},
                        tick=0.0)

        with tempfile.TemporaryDirectory(prefix="aisim_tv_ckpt_") as ckpt_dir:
            from aisim.engine.checkpoint_writer import CheckpointWriter
            CheckpointWriter(ckpt_dir).write(source, tick=0.0)

            with tempfile.TemporaryDirectory(prefix="aisim_tv_dest_") as base:
                dest = os.path.join(base, "persistent_graph.kuzu")
                view = build_temporal_view(
                    source, tick=5.0,
                    checkpoint_dir=ckpt_dir,
                    dest_dir=dest,
                )
                try:
                    # Assert the view's underlying dir is the one we asked for
                    assert os.path.isdir(dest)
                    # And it contains the TRADES_WITH edge
                    result = view._conn.execute(
                        "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
                        "RETURN a.eid, b.eid, r.volume"
                    )
                    assert result.has_next()
                finally:
                    view.close()
                # view.close() should NOT remove dest (it's persistent)
                assert os.path.isdir(dest)
    finally:
        source.close()
