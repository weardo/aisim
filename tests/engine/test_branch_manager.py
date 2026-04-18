from __future__ import annotations

import json
import os
import tempfile

import pytest

from aisim.engine.branch_manager import (
    Branch,
    BranchAlreadyExistsError,
    BranchManager,
    BranchNotFoundError,
    BranchHasChildrenError,
)


def test_create_root_branch_writes_registry_and_dirs():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm = BranchManager(root_dir=root)
        branch = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/baseline.yaml",
        )
        assert branch.name == "main"
        assert branch.parent_id is None
        assert branch.fork_tick == 0.0
        assert branch.kind == "persistent"
        assert os.path.isdir(branch.graph_dir)
        assert os.path.isdir(branch.checkpoint_dir)
        # Registry file exists
        registry = os.path.join(root, "branches.json")
        assert os.path.exists(registry)
        with open(registry) as f:
            data = json.load(f)
        assert len(data["branches"]) == 1
        assert data["branches"][0]["name"] == "main"


def test_duplicate_name_raises():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm = BranchManager(root_dir=root)
        bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        with pytest.raises(BranchAlreadyExistsError):
            bm.create_root_branch(name="main",
                                  scenario_path="scenarios/baseline.yaml")


def test_list_branches_returns_summaries():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm = BranchManager(root_dir=root)
        bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        bm.create_root_branch(name="alt", scenario_path="scenarios/baseline.yaml")
        summaries = bm.list_branches()
        assert {s.name for s in summaries} == {"main", "alt"}


def test_get_branch_returns_branch_or_raises():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm = BranchManager(root_dir=root)
        b = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        assert bm.get_branch(b.id).id == b.id
        with pytest.raises(BranchNotFoundError):
            bm.get_branch("nonexistent-uuid")


def test_registry_survives_process_restart():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm1 = BranchManager(root_dir=root)
        b = bm1.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")

        # Fresh manager pointing at same dir
        bm2 = BranchManager(root_dir=root)
        assert bm2.get_branch(b.id).name == "main"


def test_delete_branch_removes_dir_and_entry():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm = BranchManager(root_dir=root)
        b = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        bm.delete_branch(b.id)
        assert not os.path.exists(b.graph_dir)
        with pytest.raises(BranchNotFoundError):
            bm.get_branch(b.id)


def test_update_last_tick_persists():
    with tempfile.TemporaryDirectory(prefix="aisim_bm_") as root:
        bm1 = BranchManager(root_dir=root)
        b = bm1.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        bm1.update_last_tick(b.id, 150.0)

        bm2 = BranchManager(root_dir=root)
        assert bm2.get_branch(b.id).last_tick == 150.0


def test_create_branch_forks_graph_state_at_fork_tick():
    import os
    import tempfile

    from aisim.engine.branch_manager import BranchManager
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_bm_fork_") as root:
        bm = BranchManager(root_dir=root)
        main = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")

        # Simulate main running to tick 30: create a graph + checkpoint
        store = GraphStore(main.graph_dir)
        try:
            store.add_entity(0, "A", "country")
            store.add_entity(1, "B", "country")
            store.add_edge("TRADES_WITH", 0, 1,
                           {"volume": 100.0, "tariff_rate": 0.0,
                            "dependency_score": 0.5, "weight": 0.5,
                            "transfer_fn": "linear", "sectors": "",
                            "created_tick": 0.0, "updated_tick": 0.0},
                           tick=10.0)
            CheckpointWriter(main.checkpoint_dir).write(store, tick=10.0)
            store.update_edge("TRADES_WITH", 0, 1, {"volume": 200.0},
                              tick=20.0)
        finally:
            store.close()

        fork = bm.create_branch(parent_id=main.id, fork_tick=15.0, name="fork")

        # Fork's graph dir should exist and contain tick-15 state
        # (checkpoint at tick 10 + replay of mutation at tick=10 create and
        #  skipping the tick-20 update which is after fork_tick)
        assert os.path.isdir(fork.graph_dir)
        assert fork.parent_id == main.id
        assert fork.fork_tick == 15.0
        assert fork.last_tick == 15.0

        fork_store = GraphStore(fork.graph_dir)
        try:
            result = fork_store._conn.execute(
                "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
                "WHERE a.eid = 0 AND b.eid = 1 RETURN r.volume"
            )
            assert result.has_next()
            # Volume should be 100.0 (pre-tick-20 update)
            assert float(result.get_next()[0]) == 100.0
        finally:
            fork_store.close()


def test_create_branch_copies_nearest_components_parquet():
    import os
    import tempfile

    from aisim.components.economy import Economy
    from aisim.engine.branch_manager import BranchManager
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.ecs import WorldState
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_bm_ecs_") as root:
        bm = BranchManager(root_dir=root)
        main = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")

        store = GraphStore(main.graph_dir)
        state = WorldState("bm_ecs_main")
        try:
            store.add_entity(0, "A", "country")
            eid = state.create_entity()
            state.add_component(
                eid,
                Economy(
                    gdp=1000.0, inflation=0.02, unemployment=0.05,
                    trade_balance=0.0, debt_to_gdp=0.5,
                ),
            )
            CheckpointWriter(main.checkpoint_dir).write(
                store, tick=0.0, world_state=state,
            )
        finally:
            store.close()

        fork = bm.create_branch(parent_id=main.id, fork_tick=10.0, name="fork")

        # Fork should have inherited the tick-0 components parquet (nearest <= 10)
        files = os.listdir(fork.checkpoint_dir)
        assert any(f.startswith("components_") for f in files), \
            f"no components parquet in fork: {files}"


def test_delete_refuses_branch_with_children():
    import tempfile

    import pytest

    from aisim.engine.branch_manager import (
        BranchHasChildrenError, BranchManager,
    )
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_bm_del_") as root:
        bm = BranchManager(root_dir=root)
        main = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
        # Seed a checkpoint so the fork can find a nearest-before
        store = GraphStore(main.graph_dir)
        try:
            CheckpointWriter(main.checkpoint_dir).write(store, tick=0.0)
        finally:
            store.close()
        bm.create_branch(parent_id=main.id, fork_tick=0.0, name="child")
        with pytest.raises(BranchHasChildrenError):
            bm.delete_branch(main.id)


def test_lightweight_branch_returns_graphstore_and_cleans_up():
    import os
    import tempfile

    from aisim.engine.branch_manager import BranchManager
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.graph_store import GraphStore

    with tempfile.TemporaryDirectory(prefix="aisim_bm_lw_") as root:
        bm = BranchManager(root_dir=root)
        main = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")

        parent_store = GraphStore(main.graph_dir)
        try:
            parent_store.add_entity(0, "A", "country")
            parent_store.add_entity(1, "B", "country")
            parent_store.add_edge("TRADES_WITH", 0, 1,
                                  {"volume": 50.0, "tariff_rate": 0.0,
                                   "dependency_score": 0.3, "weight": 0.3,
                                   "transfer_fn": "linear", "sectors": "",
                                   "created_tick": 0.0, "updated_tick": 0.0},
                                  tick=0.0)
            CheckpointWriter(main.checkpoint_dir).write(parent_store, tick=0.0)
        finally:
            parent_store.close()

        with bm.lightweight_branch(parent_id=main.id, tick=0.5) as view:
            assert isinstance(view, GraphStore)
            result = view._conn.execute(
                "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) RETURN a.eid"
            )
            assert result.has_next()

        # Lightweight branch is NOT registered — main is the only entry.
        assert len(bm.list_branches()) == 1
        assert bm.list_branches()[0].name == "main"
