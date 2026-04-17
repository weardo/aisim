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
