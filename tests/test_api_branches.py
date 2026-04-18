from __future__ import annotations

import tempfile

from aisim.api import (
    compare_branches,
    create_branch,
    list_branches,
    open_branch_manager,
)


def test_api_create_and_list_branches():
    with tempfile.TemporaryDirectory(prefix="aisim_api_br_") as root:
        bm = open_branch_manager(root_dir=root)
        main = bm.create_root_branch(
            name="main", scenario_path="scenarios/baseline.yaml",
        )
        summaries = list_branches(bm)
        assert len(summaries) == 1
        assert summaries[0].name == "main"


def test_api_create_branch_from_main(tmp_path):
    import os
    from aisim.engine.checkpoint_writer import CheckpointWriter
    from aisim.engine.graph_store import GraphStore

    bm = open_branch_manager(root_dir=str(tmp_path / "branches"))
    main = bm.create_root_branch(name="main",
                                 scenario_path="scenarios/baseline.yaml")
    # seed a checkpoint so nearest_before works
    store = GraphStore(main.graph_dir)
    try:
        CheckpointWriter(main.checkpoint_dir).write(store, tick=0.0)
    finally:
        store.close()

    fork = create_branch(
        bm, parent_id=main.id, fork_tick=0.0, name="fork",
    )
    assert fork.parent_id == main.id
    assert os.path.isdir(fork.graph_dir)
