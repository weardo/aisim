from __future__ import annotations

import json
import os
import shutil
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from aisim.engine.branch_diff import BranchDiff, compute_diff
from aisim.engine.checkpoint_writer import CheckpointManager
from aisim.engine.graph_store import GraphStore
from aisim.engine.temporal_view import build_temporal_view


class BranchError(Exception):
    """Base class for BranchManager errors."""


class BranchNotFoundError(BranchError):
    pass


class BranchAlreadyExistsError(BranchError):
    pass


class BranchHasChildrenError(BranchError):
    pass


@dataclass
class Branch:
    id: str
    name: str
    parent_id: str | None
    fork_tick: float
    last_tick: float
    created_at: str                # ISO8601 UTC string (JSON-friendly)
    graph_dir: str
    checkpoint_dir: str
    scenario_path: str
    kind: Literal["persistent", "lightweight"] = "persistent"


@dataclass
class BranchSummary:
    id: str
    name: str
    parent_id: str | None
    fork_tick: float
    last_tick: float
    created_at: str
    kind: str


_REGISTRY_FILENAME = "branches.json"
_REGISTRY_VERSION = 1


class BranchManager:
    """Top-level object that owns the `data/branches/` directory and the
    registry of persistent branches. Does NOT import World — keeps the
    dependency arrow one-way (World -> BranchManager)."""

    def __init__(self, root_dir: str) -> None:
        self.root_dir = str(root_dir)
        os.makedirs(self.root_dir, exist_ok=True)
        self._branches: dict[str, Branch] = {}
        self._load_registry()

    # ------------------------------------------------------------------
    # Registry I/O
    # ------------------------------------------------------------------

    @property
    def _registry_path(self) -> str:
        return os.path.join(self.root_dir, _REGISTRY_FILENAME)

    def _load_registry(self) -> None:
        if not os.path.exists(self._registry_path):
            return
        with open(self._registry_path) as f:
            data = json.load(f)
        for entry in data.get("branches", []):
            branch = Branch(**entry)
            self._branches[branch.id] = branch

    def _save_registry(self) -> None:
        data = {
            "version": _REGISTRY_VERSION,
            "branches": [asdict(b) for b in self._branches.values()],
        }
        # Atomic write via rename
        tmp = self._registry_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self._registry_path)

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def create_root_branch(self, name: str, scenario_path: str) -> Branch:
        """Create a fresh, empty persistent branch with no parent.
        The branch's graph.kuzu/ dir is created but empty — callers are
        expected to attach a World that writes into it."""
        self._assert_name_available(name)
        branch_id = str(uuid.uuid4())
        branch_dir = os.path.join(self.root_dir, branch_id)
        graph_dir = os.path.join(branch_dir, "graph.kuzu")
        checkpoint_dir = os.path.join(branch_dir, "checkpoints")
        scenario_dst = os.path.join(branch_dir, "scenario.yaml")

        os.makedirs(branch_dir, exist_ok=True)
        os.makedirs(graph_dir, exist_ok=True)
        os.makedirs(checkpoint_dir, exist_ok=True)
        # Freeze a copy of the scenario YAML
        if os.path.exists(scenario_path):
            shutil.copyfile(scenario_path, scenario_dst)
        else:
            # Allow a not-yet-existing scenario for tests; write a stub
            Path(scenario_dst).write_text("# scenario not yet materialized\n")

        branch = Branch(
            id=branch_id,
            name=name,
            parent_id=None,
            fork_tick=0.0,
            last_tick=0.0,
            created_at=datetime.now(timezone.utc).isoformat(),
            graph_dir=graph_dir,
            checkpoint_dir=checkpoint_dir,
            scenario_path=scenario_dst,
            kind="persistent",
        )
        self._branches[branch_id] = branch
        self._save_registry()
        return branch

    def list_branches(self) -> list[BranchSummary]:
        return [
            BranchSummary(
                id=b.id, name=b.name, parent_id=b.parent_id,
                fork_tick=b.fork_tick, last_tick=b.last_tick,
                created_at=b.created_at, kind=b.kind,
            )
            for b in self._branches.values()
        ]

    def get_branch(self, branch_id: str) -> Branch:
        if branch_id not in self._branches:
            raise BranchNotFoundError(f"no branch with id={branch_id!r}")
        return self._branches[branch_id]

    def get_branch_by_name(self, name: str) -> Branch:
        for b in self._branches.values():
            if b.name == name:
                return b
        raise BranchNotFoundError(f"no branch named {name!r}")

    def delete_branch(self, branch_id: str) -> None:
        branch = self.get_branch(branch_id)
        children = [b for b in self._branches.values() if b.parent_id == branch_id]
        if children:
            raise BranchHasChildrenError(
                f"branch {branch.name!r} has {len(children)} child branch(es); "
                f"delete them first"
            )
        branch_dir = os.path.dirname(branch.graph_dir)
        if os.path.isdir(branch_dir):
            shutil.rmtree(branch_dir)
        del self._branches[branch_id]
        self._save_registry()

    def update_last_tick(self, branch_id: str, tick: float) -> None:
        branch = self.get_branch(branch_id)
        # Monotonic: never decrease (prevents regressing after a partial run)
        if tick > branch.last_tick:
            branch.last_tick = tick
            self._save_registry()

    def create_branch(
        self,
        parent_id: str,
        fork_tick: float,
        name: str,
        scenario_overrides: dict | None = None,
    ) -> Branch:
        """Fork `parent_id` at `fork_tick` into a new persistent branch.

        Steps:
          1. Allocate UUID + directories.
          2. Materialize parent's graph state at `fork_tick` into the
             new branch's graph.kuzu/ dir via build_temporal_view.
          3. Copy the nearest components_<tick>.parquet <= fork_tick
             from parent's checkpoints into fork's checkpoints.
          4. Write a scenario.yaml with fork_from + base_branch keys
             plus any overrides.
          5. Register in branches.json.
        """
        self._assert_name_available(name)
        parent = self.get_branch(parent_id)

        branch_id = str(uuid.uuid4())
        branch_dir = os.path.join(self.root_dir, branch_id)
        graph_dir = os.path.join(branch_dir, "graph.kuzu")
        checkpoint_dir = os.path.join(branch_dir, "checkpoints")
        scenario_dst = os.path.join(branch_dir, "scenario.yaml")
        os.makedirs(branch_dir, exist_ok=True)
        os.makedirs(checkpoint_dir, exist_ok=True)

        # Step 2: materialize parent's graph at fork_tick into graph_dir
        parent_store = GraphStore(parent.graph_dir)
        try:
            view = build_temporal_view(
                parent_store,
                tick=fork_tick,
                checkpoint_dir=parent.checkpoint_dir,
                dest_dir=graph_dir,
            )
            view.close()
        finally:
            parent_store.close()

        # Step 3: copy nearest components parquet (and matching edges parquet
        # so CheckpointManager.list_checkpoints on the fork can find a base)
        parent_mgr = CheckpointManager(parent.checkpoint_dir)
        nearest_ckpt = parent_mgr.nearest_before(fork_tick)
        if nearest_ckpt is not None:
            src_comp = parent_mgr.components_path_for(nearest_ckpt)
            if os.path.exists(src_comp):
                dst_comp = os.path.join(
                    checkpoint_dir,
                    os.path.basename(src_comp),
                )
                shutil.copyfile(src_comp, dst_comp)
            # Also copy the edges parquet
            src_edges = os.path.join(
                parent.checkpoint_dir,
                self._edges_filename(nearest_ckpt),
            )
            if os.path.exists(src_edges):
                shutil.copyfile(
                    src_edges,
                    os.path.join(checkpoint_dir,
                                 os.path.basename(src_edges)),
                )

        # Step 4: write scenario.yaml
        self._write_forked_scenario(
            parent_scenario_path=parent.scenario_path,
            dst=scenario_dst,
            fork_tick=fork_tick,
            base_branch_id=parent_id,
            overrides=scenario_overrides or {},
        )

        # Step 5: register
        branch = Branch(
            id=branch_id, name=name,
            parent_id=parent_id, fork_tick=float(fork_tick),
            last_tick=float(fork_tick),
            created_at=datetime.now(timezone.utc).isoformat(),
            graph_dir=graph_dir, checkpoint_dir=checkpoint_dir,
            scenario_path=scenario_dst, kind="persistent",
        )
        self._branches[branch_id] = branch
        self._save_registry()
        return branch

    @contextmanager
    def lightweight_branch(self, parent_id: str, tick: float):
        """Yield a read-mostly GraphStore materialized at `tick` from `parent_id`.
        Owns its own TemporaryDirectory; closed + cleaned up on context exit.
        Not registered in branches.json."""
        parent = self.get_branch(parent_id)
        parent_store = GraphStore(parent.graph_dir)
        try:
            view = build_temporal_view(
                parent_store,
                tick=tick,
                checkpoint_dir=parent.checkpoint_dir,
                dest_dir=None,    # temp-dir — auto-cleanup on close()
            )
        finally:
            parent_store.close()
        try:
            yield view
        finally:
            view.close()

    @staticmethod
    def _edges_filename(tick: float) -> str:
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return f"checkpoint_{tick_str}.parquet"

    @staticmethod
    def _write_forked_scenario(
        parent_scenario_path: str,
        dst: str,
        fork_tick: float,
        base_branch_id: str,
        overrides: dict,
    ) -> None:
        import yaml  # noqa: PLC0415

        if os.path.exists(parent_scenario_path):
            with open(parent_scenario_path) as f:
                data = yaml.safe_load(f) or {}
        else:
            data = {}

        # Shallow-merge the recognized override keys
        if "events" in overrides:
            data.setdefault("events", []).extend(overrides["events"])
        if "remove_events" in overrides:
            targets = set(overrides["remove_events"])
            data["events"] = [
                e for e in data.get("events", [])
                if e.get("id") not in targets
                and e.get("type") not in targets
            ]
        if "coefficients" in overrides:
            coefs = data.setdefault("coefficients", {})
            coefs.update(overrides["coefficients"])
        if "duration_ticks" in overrides:
            data["duration_ticks"] = overrides["duration_ticks"]

        data["fork_from"] = float(fork_tick)
        data["base_branch"] = base_branch_id

        with open(dst, "w") as f:
            yaml.safe_dump(data, f, sort_keys=False)

    def compare_branches(
        self,
        branch_a_id: str,
        branch_b_id: str,
        tick: float | None = None,
    ) -> BranchDiff:
        """Diff two branches. If tick is None, compares at
        min(a.last_tick, b.last_tick). Component diffs use the empty
        (post-init) ECS state of each branch — for a richer ECS-aware
        diff, callers can pass live WorldStates through branch_diff.compute_diff
        directly."""
        a = self.get_branch(branch_a_id)
        b = self.get_branch(branch_b_id)
        compared_at = tick if tick is not None else min(a.last_tick, b.last_tick)
        divergence = self._compute_divergence_tick(a, b)

        from aisim.engine.ecs import WorldState  # local to avoid cycles

        store_a = GraphStore(a.graph_dir)
        store_b = GraphStore(b.graph_dir)
        diff_id = uuid.uuid4().hex[:8]
        empty_a = WorldState(f"__diff_a_{a.id}_{diff_id}")
        empty_b = WorldState(f"__diff_b_{b.id}_{diff_id}")
        try:
            return compute_diff(
                store_a, empty_a, store_b, empty_b,
                compared_at_tick=compared_at,
                divergence_tick=divergence,
            )
        finally:
            store_a.close()
            store_b.close()

    def _compute_divergence_tick(self, a: Branch, b: Branch) -> float:
        if a.parent_id == b.parent_id and a.parent_id is not None:
            return max(a.fork_tick, b.fork_tick)
        if a.parent_id == b.id:
            return a.fork_tick
        if b.parent_id == a.id:
            return b.fork_tick
        return 0.0

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _assert_name_available(self, name: str) -> None:
        if any(b.name == name for b in self._branches.values()):
            raise BranchAlreadyExistsError(
                f"a branch named {name!r} already exists"
            )
