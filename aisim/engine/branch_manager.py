from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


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

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _assert_name_available(self, name: str) -> None:
        if any(b.name == name for b in self._branches.values()):
            raise BranchAlreadyExistsError(
                f"a branch named {name!r} already exists"
            )
