# Phase 5 — Branching Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add git-like branching over the Phase 4 temporal layer — analysts can fork the simulation at any past tick into an independent timeline, run divergent events, and compare branches.

**Architecture:** A `BranchManager` owns a registry of persistent branches (each is a full Kuzu directory + checkpoint dir + frozen scenario YAML). Forking at `tick=T` reuses Phase 4's `build_temporal_view(source, tick=T, dest_dir=...)` to reconstruct graph state into a new persistent directory. ECS component state is rehydrated from a new per-checkpoint component Parquet (Phase 4 extension). Each branch runs as an independent `World` instance bound to that branch's directories.

**Tech Stack:** Python 3.11+, Kuzu 0.11.3, PyArrow/Parquet, Pydantic (for component dataclasses), pytest. All on-laptop, no external services.

**Spec reference:** `docs/superpowers/specs/2026-04-17-branching-layer-design.md`

---

## Task 1: ECS Snapshot Module

Write-side primitive for capturing esper world component state to Parquet, and the matching load-side for rehydration. This is a Phase 4 extension (the temporal layer only snapshots graph state today).

**Files:**
- Create: `aisim/engine/ecs_snapshot.py`
- Create: `tests/engine/test_ecs_snapshot.py`

**Context for the engineer:**
- `WorldState` wraps esper; iterate entities via `world_state.get_entities_with(ComponentType)` — but we need to iterate *all* entities regardless of component, so we'll go through esper directly (`esper._entities` for the named context).
- Components are Pydantic dataclasses in `aisim/components/` (Economy, Military, Climate, etc.). Each has scalar fields (int/float/str/bool) and sometimes dict/list fields — the latter we skip in MVP per the spec §5.4.
- `model_dump()` on a Pydantic model returns `{field: value}` for all fields.

### Steps

- [ ] **Step 1.1: Write the failing roundtrip test**

Create `tests/engine/test_ecs_snapshot.py`:

```python
from __future__ import annotations

import os
import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.engine.ecs import WorldState
from aisim.engine.ecs_snapshot import load, write


def _make_state(name: str) -> WorldState:
    state = WorldState(name)
    eid_a = state.create_entity()
    state.add_component(eid_a, Economy(gdp=1000.0, inflation=0.02, unemployment=0.05))
    state.add_component(eid_a, Military(strength=0.8, nuclear=True))
    eid_b = state.create_entity()
    state.add_component(eid_b, Economy(gdp=500.0, inflation=0.03, unemployment=0.07))
    return state


def test_roundtrip_preserves_scalar_fields():
    src = _make_state("ecs_snap_src")
    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        write(src, path, tick=0.0)

        dst = WorldState("ecs_snap_dst")
        # Entities must exist before load (load hydrates components, not entities)
        for _ in range(2):
            dst.create_entity()
        load(path, dst)

        src_a = src.get_component(0, Economy)
        dst_a = dst.get_component(0, Economy)
        assert src_a.gdp == dst_a.gdp
        assert src_a.inflation == dst_a.inflation

        src_mil = src.get_component(0, Military)
        dst_mil = dst.get_component(0, Military)
        assert src_mil.strength == dst_mil.strength
        assert src_mil.nuclear is True
```

- [ ] **Step 1.2: Run the test and verify it fails**

Run: `pytest tests/engine/test_ecs_snapshot.py::test_roundtrip_preserves_scalar_fields -v`
Expected: `ModuleNotFoundError: No module named 'aisim.engine.ecs_snapshot'`

- [ ] **Step 1.3: Implement `ecs_snapshot.py`**

Create `aisim/engine/ecs_snapshot.py`:

```python
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq

import aisim.components as _components_pkg

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState


def _build_component_registry() -> dict[str, type]:
    """Map component class name -> class object by iterating the
    aisim.components package public exports. Built once at module import."""
    registry: dict[str, type] = {}
    for name in getattr(_components_pkg, "__all__", []):
        obj = getattr(_components_pkg, name, None)
        if isinstance(obj, type):
            registry[name] = obj
    # Fallback: if __all__ wasn't defined, walk module attributes
    if not registry:
        for name in dir(_components_pkg):
            if name.startswith("_"):
                continue
            obj = getattr(_components_pkg, name)
            if isinstance(obj, type):
                registry[name] = obj
    return registry


_COMPONENT_REGISTRY: dict[str, type] = _build_component_registry()


def _classify_value(value: object) -> tuple[float | None, str | None, bool | None] | None:
    """Return (value_num, value_str, value_bool) with exactly one set,
    or None if the value is a dict/list/unsupported type (caller skips)."""
    if isinstance(value, bool):
        return (None, None, value)
    if isinstance(value, (int, float)):
        return (float(value), None, None)
    if isinstance(value, str):
        return (None, value, None)
    return None


def write(world_state: "WorldState", path: str, tick: float) -> None:
    """Serialize every scalar component field of every entity in
    world_state to a Parquet file at `path`. Dict/list fields are
    skipped with a debug-level warning once per (component, field) pair.
    """
    rows: list[dict] = []
    skipped_reported: set[tuple[str, str]] = set()

    for eid, component in world_state.iter_all_components():
        comp_name = type(component).__name__
        try:
            dump = component.model_dump()
        except AttributeError:
            continue  # not a Pydantic component; skip
        for field, value in dump.items():
            classified = _classify_value(value)
            if classified is None:
                key = (comp_name, field)
                if key not in skipped_reported:
                    warnings.warn(
                        f"ecs_snapshot: skipping non-scalar field "
                        f"{comp_name}.{field} (type={type(value).__name__})",
                        stacklevel=2,
                    )
                    skipped_reported.add(key)
                continue
            value_num, value_str, value_bool = classified
            rows.append({
                "eid": int(eid),
                "component": comp_name,
                "field": field,
                "value_num": value_num,
                "value_str": value_str,
                "value_bool": value_bool,
                "tick": float(tick),
            })

    if not rows:
        # Write an empty marker table so the tick is still discoverable.
        table = pa.table({
            "eid": pa.array([], type=pa.int64()),
            "component": pa.array([], type=pa.string()),
            "field": pa.array([], type=pa.string()),
            "value_num": pa.array([], type=pa.float64()),
            "value_str": pa.array([], type=pa.string()),
            "value_bool": pa.array([], type=pa.bool_()),
            "tick": pa.array([], type=pa.float64()),
        })
    else:
        table = pa.Table.from_pylist(rows)
    pq.write_table(table, path)


def load(path: str, world_state: "WorldState") -> None:
    """Hydrate components on already-existing entities in world_state
    from the Parquet file at `path`. Unknown component names are skipped
    with a warning (forward-compat)."""
    table = pq.read_table(path)
    records = table.to_pylist()

    grouped: dict[int, dict[str, dict[str, object]]] = {}
    for row in records:
        eid = int(row["eid"])
        comp = row["component"]
        value = (
            row["value_num"] if row["value_num"] is not None
            else row["value_str"] if row["value_str"] is not None
            else row["value_bool"]
        )
        grouped.setdefault(eid, {}).setdefault(comp, {})[row["field"]] = value

    unknown_warned: set[str] = set()
    for eid, comp_dict in grouped.items():
        for comp_name, fields in comp_dict.items():
            component_cls = _COMPONENT_REGISTRY.get(comp_name)
            if component_cls is None:
                if comp_name not in unknown_warned:
                    warnings.warn(
                        f"ecs_snapshot: unknown component '{comp_name}' "
                        f"in checkpoint; skipping (forward-compat)",
                        stacklevel=2,
                    )
                    unknown_warned.add(comp_name)
                continue
            try:
                component = component_cls(**fields)
            except Exception as exc:
                warnings.warn(
                    f"ecs_snapshot: failed to construct {comp_name} "
                    f"for eid={eid}: {exc}",
                    stacklevel=2,
                )
                continue
            world_state.add_component(eid, component)
```

- [ ] **Step 1.4: Add `iter_all_components` to WorldState if it doesn't exist**

Check current API:

```bash
grep -n "def iter_" aisim/engine/ecs.py
grep -n "def get_component\|def add_component\|def create_entity" aisim/engine/ecs.py
```

If `iter_all_components` doesn't exist, add it to `aisim/engine/ecs.py`:

```python
def iter_all_components(self):
    """Yield (eid, component) for every component on every entity in this
    WorldState's esper context. Order within an entity is insertion order."""
    import esper
    esper.switch_world(self._world_name)
    for eid in list(esper._entities.keys()):
        for component in list(esper._entities[eid].values()):
            yield eid, component
```

(If esper's internal API names differ — check actual attribute names by running `python -c "import esper; print(dir(esper))"` — adjust accordingly. The test will pin the behavior down.)

- [ ] **Step 1.5: Run the roundtrip test**

Run: `pytest tests/engine/test_ecs_snapshot.py::test_roundtrip_preserves_scalar_fields -v`
Expected: PASS.

- [ ] **Step 1.6: Add the typed-column routing test**

Append to `tests/engine/test_ecs_snapshot.py`:

```python
def test_typed_value_columns_routed_correctly():
    import pyarrow.parquet as pq

    state = WorldState("ecs_snap_typed")
    eid = state.create_entity()
    state.add_component(eid, Military(strength=0.7, nuclear=False))

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        write(state, path, tick=0.0)

        table = pq.read_table(path).to_pylist()
        by_field = {r["field"]: r for r in table if r["component"] == "Military"}
        assert by_field["strength"]["value_num"] == 0.7
        assert by_field["strength"]["value_str"] is None
        assert by_field["strength"]["value_bool"] is None
        assert by_field["nuclear"]["value_bool"] is False
        assert by_field["nuclear"]["value_num"] is None
        assert by_field["nuclear"]["value_str"] is None
```

Run: `pytest tests/engine/test_ecs_snapshot.py::test_typed_value_columns_routed_correctly -v`
Expected: PASS.

- [ ] **Step 1.7: Add the unknown-component forward-compat test**

Append:

```python
def test_unknown_component_skipped_with_warning():
    import pyarrow as pa
    import pyarrow.parquet as pq

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        # Craft a Parquet with an unknown component name
        table = pa.table({
            "eid": [0],
            "component": ["NotAComponentType"],
            "field": ["ghost"],
            "value_num": [42.0],
            "value_str": [None],
            "value_bool": [None],
            "tick": [0.0],
        })
        pq.write_table(table, path)

        state = WorldState("ecs_snap_unknown")
        state.create_entity()
        with pytest.warns(UserWarning, match="unknown component"):
            load(path, state)
```

Run: `pytest tests/engine/test_ecs_snapshot.py::test_unknown_component_skipped_with_warning -v`
Expected: PASS.

- [ ] **Step 1.8: Add the non-scalar-field skip test**

Append:

```python
def test_dict_and_list_fields_skipped_with_warning():
    from aisim.components.history import HistoricalContext

    state = WorldState("ecs_snap_nonscalar")
    eid = state.create_entity()
    # HistoricalContext has a dict field — should be skipped
    state.add_component(eid, HistoricalContext(grievances={"x": 0.5}))

    with tempfile.TemporaryDirectory(prefix="aisim_ecs_snap_") as tmp:
        path = os.path.join(tmp, "components_tick_0.parquet")
        with pytest.warns(UserWarning, match="skipping non-scalar"):
            write(state, path, tick=0.0)
        # File exists but has no rows for the dict field
        import pyarrow.parquet as pq
        table = pq.read_table(path).to_pylist()
        hist_rows = [r for r in table if r["component"] == "HistoricalContext"]
        assert all(r["field"] != "grievances" for r in hist_rows)
```

Run: `pytest tests/engine/test_ecs_snapshot.py::test_dict_and_list_fields_skipped_with_warning -v`
Expected: PASS.

- [ ] **Step 1.9: Verify whole test module passes and commit**

Run: `pytest tests/engine/test_ecs_snapshot.py -v`
Expected: 4 passed.

Commit:

```bash
git add aisim/engine/ecs_snapshot.py aisim/engine/ecs.py tests/engine/test_ecs_snapshot.py
git commit -m "feat(phase5): ecs_snapshot — Parquet roundtrip for component state

Adds write/load primitives for persisting esper component state to
Parquet files. Long format with typed value columns (num/str/bool).
Unknown component types are skipped with a warning for forward
compatibility. Dict/list fields are skipped in MVP (documented
limitation — will be revisited if analyst feedback demands them)."
```

---

## Task 2: Extend CheckpointWriter/Manager with ECS snapshots

Wire `ecs_snapshot` into the existing Phase 4 checkpoint machinery so every checkpoint tick produces both an edge Parquet and a components Parquet.

**Files:**
- Modify: `aisim/engine/checkpoint_writer.py`
- Modify: `tests/engine/test_checkpoint_writer.py`

### Steps

- [ ] **Step 2.1: Write a failing test for paired checkpoint writes**

Add to `tests/engine/test_checkpoint_writer.py`:

```python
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
            state.create_entity()
            state.add_component(0, Economy(gdp=100.0, inflation=0.01,
                                           unemployment=0.04))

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
```

- [ ] **Step 2.2: Run and verify failure**

Run: `pytest tests/engine/test_checkpoint_writer.py::test_write_pairs_edges_with_components_when_world_state_given -v`
Expected: `TypeError: write() got an unexpected keyword argument 'world_state'`.

- [ ] **Step 2.3: Extend `CheckpointWriter.write` to accept `world_state`**

Modify `aisim/engine/checkpoint_writer.py`. Change the `write` signature and add the ECS write call:

```python
# At top of file, add import:
from aisim.engine import ecs_snapshot

# ... existing class and write method ...

class CheckpointWriter:
    # (existing __init__ unchanged)

    def write(
        self,
        graph: "GraphStore",
        tick: float,
        world_state: "WorldState | None" = None,
    ) -> str:
        """Serialize all structural edges to a Parquet file. If
        `world_state` is given, also serialize its component state to a
        sibling `components_<tick>.parquet` file.

        Returns the edge Parquet path (components path is derivable via
        `CheckpointManager.components_path_for`).
        """
        # ... existing edge-write logic unchanged ...
        path = self._write_edges(graph, tick)
        if world_state is not None:
            ecs_snapshot.write(
                world_state,
                self._components_path_for(tick),
                tick=tick,
            )
        return path

    def _write_edges(self, graph: "GraphStore", tick: float) -> str:
        # Move the body of the existing `write()` here verbatim.
        # (The previous write() body becomes this private helper.)
        rows: list[dict] = []
        for edge_type in _STRUCTURAL_EDGE_TABLES:
            result = graph._conn.execute(
                f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
                f"RETURN a.eid, b.eid, r.*"
            )
            cols = result.get_column_names()
            while result.has_next():
                row = result.get_next()
                record = {"edge_type": edge_type,
                          "source_eid": int(row[0]),
                          "target_eid": int(row[1])}
                for i, col in enumerate(cols):
                    if col in ("a.eid", "b.eid"):
                        continue
                    stripped = col.split(".", 1)[-1]
                    record[stripped] = row[i]
                rows.append(record)

        path = self._path_for(tick)
        if not rows:
            pq.write_table(
                pa.table({"edge_type": [], "source_eid": [], "target_eid": []}),
                path,
            )
            return path

        all_keys: list[str] = []
        seen = set()
        for r in rows:
            for k in r:
                if k not in seen:
                    seen.add(k)
                    all_keys.append(k)
        columns: dict[str, list] = {k: [] for k in all_keys}
        for r in rows:
            for k in all_keys:
                columns[k].append(r.get(k))
        pq.write_table(pa.table(columns), path)
        return path

    def _components_path_for(self, tick: float) -> str:
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(self.checkpoint_dir,
                            f"components_{tick_str}.parquet")

    # _path_for stays as-is (names the edges file)
```

Also add to `CheckpointManager`:

```python
class CheckpointManager:
    # ... existing methods ...

    def components_path_for(self, tick: float) -> str:
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(self.checkpoint_dir,
                            f"components_{tick_str}.parquet")

    def has_components(self, tick: float) -> bool:
        return os.path.exists(self.components_path_for(tick))
```

Add `TYPE_CHECKING` import if needed:

```python
if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.graph_store import GraphStore
```

- [ ] **Step 2.4: Run the two new tests**

Run: `pytest tests/engine/test_checkpoint_writer.py -v`
Expected: all tests pass, including pre-existing ones.

- [ ] **Step 2.5: Commit**

```bash
git add aisim/engine/checkpoint_writer.py tests/engine/test_checkpoint_writer.py
git commit -m "feat(phase5): CheckpointWriter optionally pairs edges with ECS

Adds optional world_state param to CheckpointWriter.write. When given,
writes components_<tick>.parquet alongside the existing edge parquet.
CheckpointManager gains components_path_for and has_components helpers.
Back-compat: existing call sites that omit world_state produce only the
edge checkpoint (unchanged behavior)."
```

---

## Task 3: `build_temporal_view` accepts `dest_dir`

Generalize Phase 4's temporal view builder so persistent branches can materialize into a caller-specified directory instead of a TemporaryDirectory.

**Files:**
- Modify: `aisim/engine/temporal_view.py`
- Modify: `tests/engine/test_temporal_view.py`

### Steps

- [ ] **Step 3.1: Write the failing persistent-dir test**

Add to `tests/engine/test_temporal_view.py`:

```python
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
```

- [ ] **Step 3.2: Run and verify failure**

Run: `pytest tests/engine/test_temporal_view.py::test_build_temporal_view_writes_to_dest_dir_when_given -v`
Expected: `TypeError: build_temporal_view() got an unexpected keyword argument 'dest_dir'`.

- [ ] **Step 3.3: Add `dest_dir` param to `build_temporal_view`**

Modify `aisim/engine/temporal_view.py`. Change the signature and the temp-dir branch:

```python
def build_temporal_view(
    source: "GraphStore",
    tick: float,
    checkpoint_dir: str,
    dest_dir: str | None = None,
) -> "GraphStore":
    """Materialize the graph state at `tick` into a fresh Kuzu DB.

    If `dest_dir` is None (default), the view is created in a
    TemporaryDirectory owned by the returned GraphStore — cleaned up on
    close() or GC (Phase 4 lightweight-branch behavior).

    If `dest_dir` is given, the view is created as a persistent Kuzu
    database at that path. The returned GraphStore does NOT own the dir;
    close() releases the connection but the directory remains on disk —
    callers (e.g. BranchManager) own lifecycle.

    Algorithm is identical in both cases:
      1. Find nearest checkpoint <= tick.
      2. Copy Entity nodes from source.
      3. Insert checkpoint edges (silent; no mutation log).
      4. Replay mutation log in (ckpt_tick, tick].
    """
    from aisim.engine.graph_store import GraphStore

    manager = CheckpointManager(checkpoint_dir)
    ckpt_tick = manager.nearest_before(tick)

    if dest_dir is None:
        view = GraphStore.create_temp(prefix="aisim_temporal_")
    else:
        view = GraphStore(dest_dir)   # persistent — no temp dir ownership

    # (the rest of the function body — entity copy, checkpoint edge
    # insert, mutation replay — is unchanged)
    # ... existing code ...
    return view
```

(Keep everything else in the function identical. The only change is the
two-branch construction of `view`.)

- [ ] **Step 3.4: Run the new test plus existing temporal_view tests**

Run: `pytest tests/engine/test_temporal_view.py -v`
Expected: all pass (existing 4 + new 1).

- [ ] **Step 3.5: Commit**

```bash
git add aisim/engine/temporal_view.py tests/engine/test_temporal_view.py
git commit -m "feat(phase5): build_temporal_view accepts dest_dir for persistent views

When dest_dir is None (default), behaves exactly as before: creates a
self-cleaning GraphStore in a TemporaryDirectory for lightweight views.
When dest_dir is given, materializes into a persistent Kuzu directory
whose lifecycle the caller owns. This is the hook BranchManager needs
to fork a branch into its own on-disk directory."
```

---

## Task 4: BranchManager core (registry + CRUD)

Create the top-level `BranchManager` with directory layout, registry persistence, and root-branch creation. Do *not* wire fork/lightweight/diff yet — those come in tasks 5-7.

**Files:**
- Create: `aisim/engine/branch_manager.py`
- Create: `tests/engine/test_branch_manager.py`

### Steps

- [ ] **Step 4.1: Write the failing CRUD test**

Create `tests/engine/test_branch_manager.py`:

```python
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
```

- [ ] **Step 4.2: Run and verify failure**

Run: `pytest tests/engine/test_branch_manager.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.engine.branch_manager'`.

- [ ] **Step 4.3: Implement `branch_manager.py` (CRUD subset)**

Create `aisim/engine/branch_manager.py`:

```python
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
```

- [ ] **Step 4.4: Run tests and verify all pass**

Run: `pytest tests/engine/test_branch_manager.py -v`
Expected: 7 passed.

- [ ] **Step 4.5: Commit**

```bash
git add aisim/engine/branch_manager.py tests/engine/test_branch_manager.py
git commit -m "feat(phase5): BranchManager core — registry, CRUD, last_tick tracking

Adds the top-level registry for persistent branches under a root_dir
(default data/branches/). Each branch owns a graph.kuzu/ dir, a
checkpoints/ dir, and a frozen scenario.yaml. Registry persists to
branches.json with atomic writes. Includes children-first safety
on delete, duplicate-name rejection, and monotonic last_tick updates.

Does not yet include forking (Task 5), lightweight branches (Task 6),
or diffing (Task 7)."
```

---

## Task 5: BranchManager.create_branch — fork from past

Add the fork-from-past operation. Reuses `build_temporal_view(dest_dir=...)` from Task 3 and copies nearest component Parquet from the parent's checkpoint dir.

**Files:**
- Modify: `aisim/engine/branch_manager.py`
- Modify: `tests/engine/test_branch_manager.py`

### Steps

- [ ] **Step 5.1: Write the failing fork test**

Add to `tests/engine/test_branch_manager.py`:

```python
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
            state.create_entity()
            state.add_component(0, Economy(gdp=1000.0, inflation=0.02,
                                           unemployment=0.05))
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
```

- [ ] **Step 5.2: Run and verify the fork tests fail**

Run: `pytest tests/engine/test_branch_manager.py::test_create_branch_forks_graph_state_at_fork_tick -v`
Expected: `AttributeError: 'BranchManager' object has no attribute 'create_branch'`.

- [ ] **Step 5.3: Implement `create_branch`**

Add to `aisim/engine/branch_manager.py`:

```python
# Add imports at the top
import glob
from aisim.engine.checkpoint_writer import CheckpointManager
from aisim.engine.graph_store import GraphStore
from aisim.engine.temporal_view import build_temporal_view


class BranchManager:
    # ... existing methods ...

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

        # Step 3: copy nearest components parquet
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
            # Also copy the edges parquet so checkpoints/ is a valid
            # starting state (CheckpointManager.list_checkpoints expects
            # edges files, not components files).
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
        import yaml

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
```

- [ ] **Step 5.4: Run the three new tests**

Run: `pytest tests/engine/test_branch_manager.py -v`
Expected: all 10 tests pass (7 from Task 4 + 3 new).

- [ ] **Step 5.5: Commit**

```bash
git add aisim/engine/branch_manager.py tests/engine/test_branch_manager.py
git commit -m "feat(phase5): BranchManager.create_branch — fork from past tick

Materializes the parent branch's graph at fork_tick using Phase 4's
build_temporal_view with dest_dir=<new branch's graph.kuzu>. Copies
the nearest components parquet (<=fork_tick) from parent into the
fork's checkpoint dir, and writes a scenario.yaml with fork_from +
base_branch fields plus any scenario_overrides."
```

---

## Task 6: BranchManager.lightweight_branch — read-only hypothetical views

Add the context-manager helper for cheap, non-registered branches.

**Files:**
- Modify: `aisim/engine/branch_manager.py`
- Modify: `tests/engine/test_branch_manager.py`

### Steps

- [ ] **Step 6.1: Write the failing test**

Add to `tests/engine/test_branch_manager.py`:

```python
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

        captured_path: list[str] = []
        with bm.lightweight_branch(parent_id=main.id, tick=0.5) as view:
            assert isinstance(view, GraphStore)
            captured_path.append(view._db_path if hasattr(view, "_db_path") else "")
            result = view._conn.execute(
                "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) RETURN a.eid"
            )
            assert result.has_next()

        # After context exit, the view's temp dir should be gone.
        # (We verify indirectly: the path from captured_path, if recorded,
        # should no longer exist. Phase 4's create_temp uses weakref
        # finalizers; GC may defer cleanup until context exit explicitly
        # closes.)
        # Nothing in the branches registry — no persistent entry
        assert len(bm.list_branches()) == 1  # just "main"
```

- [ ] **Step 6.2: Run and verify failure**

Run: `pytest tests/engine/test_branch_manager.py::test_lightweight_branch_returns_graphstore_and_cleans_up -v`
Expected: `AttributeError: 'BranchManager' object has no attribute 'lightweight_branch'`.

- [ ] **Step 6.3: Implement `lightweight_branch`**

Add to `aisim/engine/branch_manager.py`:

```python
from contextlib import contextmanager

class BranchManager:
    # ... existing methods ...

    @contextmanager
    def lightweight_branch(self, parent_id: str, tick: float):
        """Yield a read-mostly GraphStore materialized at `tick` from
        `parent_id`. The store owns its own TemporaryDirectory and is
        closed + cleaned up on context exit. Not registered in
        branches.json."""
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
```

- [ ] **Step 6.4: Run the test**

Run: `pytest tests/engine/test_branch_manager.py::test_lightweight_branch_returns_graphstore_and_cleans_up -v`
Expected: PASS.

- [ ] **Step 6.5: Commit**

```bash
git add aisim/engine/branch_manager.py tests/engine/test_branch_manager.py
git commit -m "feat(phase5): BranchManager.lightweight_branch context manager

Yields a temp-dir-backed GraphStore materialized at a given tick via
build_temporal_view(dest_dir=None). Auto-closes on context exit; the
underlying TemporaryDirectory is cleaned up by Phase 4's finalizer
machinery. Not registered in branches.json — purely ephemeral."
```

---

## Task 7: BranchDiff — compare two branches

**Files:**
- Create: `aisim/engine/branch_diff.py`
- Create: `tests/engine/test_branch_diff.py`
- Modify: `aisim/engine/branch_manager.py` (add `compare_branches` method)

### Steps

- [ ] **Step 7.1: Write the failing diff test**

Create `tests/engine/test_branch_diff.py`:

```python
from __future__ import annotations

import tempfile

from aisim.components.economy import Economy
from aisim.engine.branch_diff import EdgeDiff, EntityDiff, compute_diff
from aisim.engine.ecs import WorldState
from aisim.engine.graph_store import GraphStore


def _seed_store(prefix: str) -> GraphStore:
    g = GraphStore.create_temp(prefix=prefix)
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    g.add_edge("TRADES_WITH", 0, 1,
               {"volume": 100.0, "tariff_rate": 0.0,
                "dependency_score": 0.5, "weight": 0.5,
                "transfer_fn": "linear", "sectors": "",
                "created_tick": 0.0, "updated_tick": 0.0},
               tick=0.0)
    return g


def test_identical_branches_produce_empty_diff():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    state_a = WorldState("diff_state_a")
    state_b = WorldState("diff_state_b")
    try:
        diff = compute_diff(a, state_a, b, state_b, compared_at_tick=0.0)
        assert diff.entity_diffs == []
        assert diff.edge_diffs == []
    finally:
        a.close()
        b.close()


def test_edge_volume_drift_appears_in_edge_diffs():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    b.update_edge("TRADES_WITH", 0, 1, {"volume": 200.0}, tick=5.0)
    try:
        diff = compute_diff(
            a, WorldState("diff_a"), b, WorldState("diff_b"),
            compared_at_tick=5.0,
        )
        vol_diffs = [d for d in diff.edge_diffs if d.field == "volume"]
        assert len(vol_diffs) == 1
        assert vol_diffs[0].value_a == 100.0
        assert vol_diffs[0].value_b == 200.0
    finally:
        a.close()
        b.close()


def test_component_field_drift_appears_in_entity_diffs():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    state_a = WorldState("diff_state_a_ecs")
    state_b = WorldState("diff_state_b_ecs")
    state_a.create_entity(); state_a.create_entity()
    state_b.create_entity(); state_b.create_entity()
    state_a.add_component(0, Economy(gdp=1000.0, inflation=0.02, unemployment=0.05))
    state_b.add_component(0, Economy(gdp=800.0, inflation=0.02, unemployment=0.05))
    try:
        diff = compute_diff(a, state_a, b, state_b, compared_at_tick=0.0)
        gdp_diffs = [d for d in diff.entity_diffs
                     if d.component == "Economy" and d.field == "gdp"]
        assert len(gdp_diffs) == 1
        assert gdp_diffs[0].value_a == 1000.0
        assert gdp_diffs[0].value_b == 800.0
        assert gdp_diffs[0].delta == -200.0
    finally:
        a.close()
        b.close()


def test_edge_missing_in_b_reported():
    a = _seed_store("aisim_diff_a_")
    b = GraphStore.create_temp(prefix="aisim_diff_b_")
    b.add_entity(0, "A", "country")
    b.add_entity(1, "B", "country")
    try:
        diff = compute_diff(
            a, WorldState("diff_a_missing"), b, WorldState("diff_b_missing"),
            compared_at_tick=0.0,
        )
        assert any(d.value_b is None and d.value_a is not None
                   and d.edge_type == "TRADES_WITH"
                   for d in diff.edge_diffs)
    finally:
        a.close()
        b.close()
```

- [ ] **Step 7.2: Run and verify failure**

Run: `pytest tests/engine/test_branch_diff.py -v`
Expected: `ModuleNotFoundError: No module named 'aisim.engine.branch_diff'`.

- [ ] **Step 7.3: Implement `branch_diff.py`**

Create `aisim/engine/branch_diff.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.graph_store import GraphStore


_STRUCTURAL_EDGE_TABLES: tuple[str, ...] = (
    "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
    "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
)


@dataclass
class EntityDiff:
    eid: int
    component: str
    field: str
    value_a: float | str | bool | None
    value_b: float | str | bool | None
    delta: float | None = None


@dataclass
class EdgeDiff:
    edge_type: str
    source_eid: int
    target_eid: int
    field: str | None
    value_a: float | str | bool | None
    value_b: float | str | bool | None


@dataclass
class BranchDiff:
    divergence_tick: float
    compared_at_tick: float
    entity_diffs: list[EntityDiff] = field(default_factory=list)
    edge_diffs: list[EdgeDiff] = field(default_factory=list)
    event_count_a: int = 0
    event_count_b: int = 0


def _collect_edges(store: "GraphStore") -> dict[tuple[str, int, int], dict]:
    """Return {(edge_type, src, tgt): {field: value}} for all structural edges."""
    out: dict[tuple[str, int, int], dict] = {}
    for edge_type in _STRUCTURAL_EDGE_TABLES:
        result = store._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"RETURN a.eid, b.eid, r.*"
        )
        cols = result.get_column_names()
        while result.has_next():
            row = result.get_next()
            src = int(row[0]); tgt = int(row[1])
            record: dict = {}
            for i, col in enumerate(cols):
                if col in ("a.eid", "b.eid"):
                    continue
                stripped = col.split(".", 1)[-1]
                record[stripped] = row[i]
            out[(edge_type, src, tgt)] = record
    return out


def _collect_components(world_state: "WorldState") -> dict[tuple[int, str, str], object]:
    """Return {(eid, component, field): value} for all scalar component fields."""
    out: dict[tuple[int, str, str], object] = {}
    for eid, component in world_state.iter_all_components():
        comp_name = type(component).__name__
        try:
            dump = component.model_dump()
        except AttributeError:
            continue
        for field_name, value in dump.items():
            if isinstance(value, (bool, int, float, str)):
                out[(int(eid), comp_name, field_name)] = value
    return out


def compute_diff(
    store_a: "GraphStore",
    state_a: "WorldState",
    store_b: "GraphStore",
    state_b: "WorldState",
    compared_at_tick: float,
    divergence_tick: float = 0.0,
    event_count_a: int = 0,
    event_count_b: int = 0,
) -> BranchDiff:
    edges_a = _collect_edges(store_a)
    edges_b = _collect_edges(store_b)
    comps_a = _collect_components(state_a)
    comps_b = _collect_components(state_b)

    edge_diffs: list[EdgeDiff] = []
    for key in set(edges_a) | set(edges_b):
        edge_type, src, tgt = key
        a_props = edges_a.get(key)
        b_props = edges_b.get(key)
        if a_props is None:
            # Edge exists only in B: emit one diff per field
            for f, v in b_props.items():
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, None, v))
            continue
        if b_props is None:
            for f, v in a_props.items():
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, v, None))
            continue
        for f in set(a_props) | set(b_props):
            av = a_props.get(f)
            bv = b_props.get(f)
            if av != bv:
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, av, bv))

    entity_diffs: list[EntityDiff] = []
    for key in set(comps_a) | set(comps_b):
        eid, comp, field_name = key
        av = comps_a.get(key)
        bv = comps_b.get(key)
        if av == bv:
            continue
        delta = None
        if isinstance(av, (int, float)) and isinstance(bv, (int, float)):
            delta = float(bv) - float(av)
        entity_diffs.append(EntityDiff(eid, comp, field_name, av, bv, delta))

    return BranchDiff(
        divergence_tick=divergence_tick,
        compared_at_tick=compared_at_tick,
        entity_diffs=entity_diffs,
        edge_diffs=edge_diffs,
        event_count_a=event_count_a,
        event_count_b=event_count_b,
    )
```

- [ ] **Step 7.4: Add `compare_branches` to BranchManager**

Append to `aisim/engine/branch_manager.py`:

```python
# Add import at top
from aisim.engine.branch_diff import BranchDiff, compute_diff


class BranchManager:
    # ... existing ...

    def compare_branches(
        self,
        branch_a_id: str,
        branch_b_id: str,
        tick: float | None = None,
    ) -> BranchDiff:
        """Diff two branches. If tick is None, compares at
        min(a.last_tick, b.last_tick)."""
        a = self.get_branch(branch_a_id)
        b = self.get_branch(branch_b_id)
        compared_at = tick if tick is not None else min(a.last_tick, b.last_tick)
        divergence = self._compute_divergence_tick(a, b)

        # For MVP: compare graph state directly from each branch's graph_dir.
        # Component state comparison requires a live WorldState, which the
        # caller owns — BranchManager doesn't. So compare_branches below
        # diffs only edges. A helper compare_live() that accepts two
        # WorldState objects handles the ECS-diff case when available.
        from aisim.engine.graph_store import GraphStore
        from aisim.engine.ecs import WorldState

        store_a = GraphStore(a.graph_dir)
        store_b = GraphStore(b.graph_dir)
        empty_a = WorldState(f"__diff_a_{a.id}")
        empty_b = WorldState(f"__diff_b_{b.id}")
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
```

- [ ] **Step 7.5: Run the diff tests**

Run: `pytest tests/engine/test_branch_diff.py -v`
Expected: 4 passed.

- [ ] **Step 7.6: Commit**

```bash
git add aisim/engine/branch_diff.py aisim/engine/branch_manager.py tests/engine/test_branch_diff.py
git commit -m "feat(phase5): BranchDiff + BranchManager.compare_branches

Diff algorithm walks all 8 structural edge tables and every scalar
component field, producing EntityDiff + EdgeDiff lists. Python-side
(dict subtraction); scales fine to 200 entities * 60 fields. Missing
edges/components are reported with value_b=None (or value_a=None).
divergence_tick is computed from parent_id relationships; compared_at_tick
defaults to min(a.last_tick, b.last_tick)."
```

---

## Task 8: Scenario extensions — `fork_from`, `base_branch`, overrides

Extend `Scenario.load` so a forked scenario YAML is parseable and the `fork_from` value survives roundtrip.

**Files:**
- Modify: `aisim/scenario.py`
- Create: `tests/test_scenario_fork_fields.py` (or extend existing `tests/test_scenario.py`)

### Steps

- [ ] **Step 8.1: Write the failing scenario-fields test**

Add to `tests/test_scenario.py` (or create a new test file if that one is strict about adding to it):

```python
def test_scenario_parses_fork_from_and_base_branch():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "forked-scenario"
start_date: "2026-01-01"
duration_ticks: 200
base_data: "data/world_2026"
fork_from: 100.0
base_branch: "a5c3-uuid"
events:
  - tick: 101
    type: diplomatic_intervention
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.fork_from == 100.0
    assert scn.base_branch == "a5c3-uuid"
    assert len(scn.events) == 1


def test_scenario_without_fork_fields_defaults_to_none():
    import tempfile
    from aisim.scenario import Scenario

    yaml_body = """
name: "plain"
start_date: "2026-01-01"
duration_ticks: 100
base_data: "data/world_2026"
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False,
    ) as f:
        f.write(yaml_body)
        path = f.name

    scn = Scenario.load(path)
    assert scn.fork_from is None
    assert scn.base_branch is None
```

- [ ] **Step 8.2: Run and verify failure**

Run: `pytest tests/test_scenario.py::test_scenario_parses_fork_from_and_base_branch -v`
Expected: `AttributeError: 'Scenario' object has no attribute 'fork_from'`.

- [ ] **Step 8.3: Extend `Scenario`**

Modify `aisim/scenario.py`:

```python
@dataclass
class Scenario:
    name: str
    start_date: str
    duration_ticks: int
    base_data: str
    events: list[dict[str, Any]] = field(default_factory=list)
    overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    outputs: list[dict[str, Any]] = field(default_factory=list)
    event_database: str | None = None
    fork_from: float | None = None         # NEW
    base_branch: str | None = None         # NEW

    @classmethod
    def load(cls, path: str) -> Scenario:
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls(
            name=data["name"],
            start_date=data.get("start_date", "2026-01-01"),
            duration_ticks=data.get("duration_ticks", 365),
            base_data=data.get("base_data", "data/world_2026"),
            events=data.get("events", []),
            overrides=data.get("overrides", {}),
            outputs=data.get("outputs", []),
            event_database=data.get("event_database", None),
            fork_from=data.get("fork_from", None),
            base_branch=data.get("base_branch", None),
        )
```

- [ ] **Step 8.4: Run the two new tests**

Run: `pytest tests/test_scenario.py -v`
Expected: all pass (existing 3 + new 2).

- [ ] **Step 8.5: Commit**

```bash
git add aisim/scenario.py tests/test_scenario.py
git commit -m "feat(phase5): Scenario supports fork_from and base_branch fields

Adds optional fork_from (float) and base_branch (str) to Scenario.
Absent fields default to None — fully back-compat with existing
scenarios. BranchManager writes these fields when creating a forked
branch's scenario.yaml so the World running that branch can detect
the fork at init."
```

---

## Task 9: World integration

Wire `BranchManager` + `branch_id` into `World`. When `fork_from` is present in the scenario, hydrate ECS components from the nearest component Parquet and start the event stream at `fork_tick`. When a `branch_manager` is supplied, checkpoint writes pass the `WorldState` and update `branch.last_tick`.

**Files:**
- Modify: `aisim/world.py`

### Steps

- [ ] **Step 9.1: Read the current World.__init__ and identify insertion points**

Run: `grep -n "def __init__\|def from_scenario\|def _load_data\|def _register_recurring\|def _schedule_events\|CheckpointWriter" aisim/world.py`

Make note of line numbers. The plan references concepts, not hardcoded line numbers, because those will shift as tasks land — but the engineer needs to know which method each change goes into.

- [ ] **Step 9.2: Write the failing "fork World uses branch's dirs" test**

Add to `tests/test_integration.py` (or a new `tests/test_world_branching.py`):

```python
def test_world_binds_to_branch_dirs_when_branch_manager_given():
    import os
    import tempfile

    from aisim.engine.branch_manager import BranchManager
    from aisim.world import World

    with tempfile.TemporaryDirectory(prefix="aisim_world_br_") as root:
        bm = BranchManager(root_dir=root)
        branch = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/baseline.yaml",
        )

        world = World.from_scenario(
            "scenarios/baseline.yaml",
            branch_manager=bm,
            branch_id=branch.id,
        )
        try:
            assert world._graph_dir == branch.graph_dir
            assert world._checkpoint_dir == branch.checkpoint_dir
        finally:
            world.cleanup()


def test_world_without_branch_manager_still_works():
    """Back-compat: existing callers that don't pass branch_manager keep working."""
    from aisim.world import World

    world = World.from_scenario("scenarios/baseline.yaml")
    try:
        assert world._graph_dir is not None
        assert world._checkpoint_dir is not None
    finally:
        world.cleanup()
```

- [ ] **Step 9.3: Run and verify failure**

Run: `pytest tests/test_integration.py::test_world_binds_to_branch_dirs_when_branch_manager_given -v`
Expected: `TypeError: from_scenario() got an unexpected keyword argument 'branch_manager'`.

- [ ] **Step 9.4: Extend `World` to accept branch_manager + branch_id**

Modify `aisim/world.py`. Changes land in two places: `__init__` (store refs, use branch dirs if given, detect fork_from) and `run_to` (update last_tick on exit). The concrete edits:

(a) In `World.__init__`, replace the graph/checkpoint temp-dir block with:

```python
# --- replace the existing temp-dir block with: ---
self._branch_manager = branch_manager
self._branch_id = branch_id

if branch_manager is not None and branch_id is not None:
    branch = branch_manager.get_branch(branch_id)
    self._graph_dir = branch.graph_dir
    self._checkpoint_dir = branch.checkpoint_dir
    self._graph_tmpdir = None        # we don't own these dirs
    self._checkpoint_tmpdir = None
    self.graph = GraphStore(self._graph_dir)
else:
    # Back-compat: self-owning temp dirs (Phase 4 behavior)
    self._graph_tmpdir = tempfile.TemporaryDirectory(prefix="aisim_graph_")
    self._graph_dir = self._graph_tmpdir.name
    self._checkpoint_tmpdir = tempfile.TemporaryDirectory(
        prefix="aisim_ckpt_",
    )
    self._checkpoint_dir = self._checkpoint_tmpdir.name
    self.graph = GraphStore(self._graph_dir)
```

(b) Update `from_scenario` to accept and forward the new kwargs:

```python
@classmethod
def from_scenario(
    cls,
    scenario_path: str,
    *,
    branch_manager: "BranchManager | None" = None,
    branch_id: str | None = None,
) -> "World":
    scenario = Scenario.load(scenario_path)
    return cls(
        scenario,
        branch_manager=branch_manager,
        branch_id=branch_id,
    )
```

(c) After the existing `_load_data() / _apply_overrides() / _schedule_events() / _register_recurring_events()` sequence and BEFORE the tick-0 checkpoint write, add the fork hydration path:

```python
# Phase 5: if this is a forked scenario, hydrate ECS from the nearest
# component checkpoint and shift simulation time to fork_tick.
if self.scenario.fork_from is not None:
    from aisim.engine import ecs_snapshot
    from aisim.engine.checkpoint_writer import CheckpointManager
    mgr = CheckpointManager(self._checkpoint_dir)
    fork_tick = float(self.scenario.fork_from)
    nearest = mgr.nearest_before(fork_tick)
    if nearest is not None and mgr.has_components(nearest):
        ecs_snapshot.load(mgr.components_path_for(nearest), self.state)

    # Drop events already dispatched before fork_tick.
    self._prune_events_before(fork_tick)

    # Shift stream's notion of "now" to fork_tick.
    self.stream._now = fork_tick
    self._next_checkpoint_tick = max(
        self._next_checkpoint_tick,
        fork_tick + self._checkpoint_interval_ticks,
    )
```

(d) Add helper `_prune_events_before` to `World`:

```python
def _prune_events_before(self, fork_tick: float) -> None:
    """Drop events in the stream whose time <= fork_tick, so a forked
    World doesn't re-dispatch events that already happened on the parent."""
    import heapq
    kept = [item for item in self.stream._queue if item[0] > fork_tick]
    heapq.heapify(kept)
    self.stream._queue = kept
```

(e) Pass `world_state=self.state` to `CheckpointWriter.write` inside `run_to`:

```python
# in the periodic-checkpoint block:
CheckpointWriter(self._checkpoint_dir).write(
    self.graph, tick=self._next_checkpoint_tick,
    world_state=self.state,
)
```

And likewise in the tick-0 checkpoint write at __init__ end:

```python
CheckpointWriter(self._checkpoint_dir).write(
    self.graph, tick=0.0, world_state=self.state,
)
```

(f) At the END of `run_to(until_tick)`, update `last_tick` on the branch:

```python
# after the final-checkpoint-flush loop at end of run_to:
if self._branch_manager is not None and self._branch_id is not None:
    self._branch_manager.update_last_tick(
        self._branch_id, float(until_tick),
    )
```

(g) In `close()`, skip the tmpdir cleanup when we don't own them (branch-bound):

```python
def close(self) -> None:
    self.provenance.close()
    try:
        self.graph.close()
    except Exception:
        pass
    if self._graph_tmpdir is not None:
        try:
            self._graph_tmpdir.cleanup()
        except Exception:
            pass
    if self._checkpoint_tmpdir is not None:
        try:
            self._checkpoint_tmpdir.cleanup()
        except Exception:
            pass
```

- [ ] **Step 9.5: Run the two new world tests**

Run: `pytest tests/test_integration.py::test_world_binds_to_branch_dirs_when_branch_manager_given tests/test_integration.py::test_world_without_branch_manager_still_works -v`
Expected: both PASS.

- [ ] **Step 9.6: Run the full test suite to catch regressions**

Run: `pytest -x`
Expected: all green (previously 359 + new tests from tasks 1-8).

- [ ] **Step 9.7: Commit**

```bash
git add aisim/world.py tests/test_integration.py
git commit -m "feat(phase5): World integrates with BranchManager

Optional branch_manager + branch_id kwargs to World.__init__ and
World.from_scenario. When provided, World binds its graph_dir and
checkpoint_dir to the branch's directories instead of creating fresh
TemporaryDirectory instances, and threads WorldState into every
checkpoint write so ECS state is paired with edge snapshots. When
Scenario.fork_from is set, World hydrates components from the nearest
component parquet and prunes events <= fork_tick from the stream.
World.run_to updates branch.last_tick on the BranchManager at end."
```

---

## Task 10: Public API wrappers in `api.py`

Thin conveniences so analysts don't reach into internal modules directly.

**Files:**
- Modify: `aisim/api.py`
- Create: `tests/test_api_branches.py`

### Steps

- [ ] **Step 10.1: Inspect current api.py**

Run: `grep -n "^def \|^class " aisim/api.py`

Note the existing public surface so new functions fit in style.

- [ ] **Step 10.2: Write the failing API-level test**

Create `tests/test_api_branches.py`:

```python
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
```

- [ ] **Step 10.3: Run and verify failure**

Run: `pytest tests/test_api_branches.py -v`
Expected: `ImportError: cannot import name 'open_branch_manager' from 'aisim.api'`.

- [ ] **Step 10.4: Add API functions to `aisim/api.py`**

Append to `aisim/api.py`:

```python
# Phase 5 branching API

from aisim.engine.branch_manager import (
    Branch, BranchManager, BranchSummary,
)
from aisim.engine.branch_diff import BranchDiff


def open_branch_manager(root_dir: str) -> BranchManager:
    """Open a BranchManager rooted at root_dir (creates it if missing)."""
    return BranchManager(root_dir=root_dir)


def list_branches(bm: BranchManager) -> list[BranchSummary]:
    return bm.list_branches()


def create_branch(
    bm: BranchManager,
    parent_id: str,
    fork_tick: float,
    name: str,
    scenario_overrides: dict | None = None,
) -> Branch:
    return bm.create_branch(
        parent_id=parent_id,
        fork_tick=fork_tick,
        name=name,
        scenario_overrides=scenario_overrides,
    )


def delete_branch(bm: BranchManager, branch_id: str) -> None:
    bm.delete_branch(branch_id)


def compare_branches(
    bm: BranchManager,
    branch_a_id: str,
    branch_b_id: str,
    tick: float | None = None,
) -> BranchDiff:
    return bm.compare_branches(branch_a_id, branch_b_id, tick=tick)
```

- [ ] **Step 10.5: Run the API tests**

Run: `pytest tests/test_api_branches.py -v`
Expected: 2 PASS.

- [ ] **Step 10.6: Commit**

```bash
git add aisim/api.py tests/test_api_branches.py
git commit -m "feat(phase5): api.py wrappers for branching operations

Exposes open_branch_manager, list_branches, create_branch,
delete_branch, compare_branches as top-level public API. Thin
pass-throughs to BranchManager so analyst code doesn't reach into
aisim.engine.*."
```

---

## Task 11: End-to-end integration test

**Files:**
- Create: `tests/test_branching_integration.py`

### Steps

- [ ] **Step 11.1: Write the end-to-end fork + diff test**

Create `tests/test_branching_integration.py`:

```python
"""End-to-end branching: fork a running scenario at a past tick, inject
an overriding scenario override, run the fork forward, and verify
compare_branches reports expected divergence."""

from __future__ import annotations

import tempfile

from aisim.api import (
    compare_branches,
    create_branch,
    open_branch_manager,
)
from aisim.world import World


def test_fork_diverges_from_parent_on_edge_state():
    with tempfile.TemporaryDirectory(prefix="aisim_e2e_br_") as root:
        bm = open_branch_manager(root_dir=root)
        main = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/sanctions_cascade.yaml",
        )

        # Run main to tick 60
        main_world = World.from_scenario(
            main.scenario_path, branch_manager=bm, branch_id=main.id,
        )
        main_world.quiet = True
        main_world.scenario.duration_ticks = 60
        main_world.run()

        # Fork main at tick 30 (before the typical sanction event)
        fork = create_branch(bm, parent_id=main.id, fork_tick=30.0,
                             name="no-sanction")
        # The fork's scenario.yaml inherits main's events + adds nothing.
        # For a real "remove retaliation" fork, we'd use scenario_overrides
        # to strip specific events; for this integration test the mere
        # fact of divergent run paths (heartbeats + threshold-triggered
        # sanction timing varying) is enough to produce some diff.

        fork_world = World.from_scenario(
            fork.scenario_path, branch_manager=bm, branch_id=fork.id,
        )
        fork_world.quiet = True
        fork_world.run_to(60.0)

        # Compare at tick 60
        diff = compare_branches(bm, main.id, fork.id, tick=60.0)
        assert diff.compared_at_tick == 60.0
        # Expect at least some edge or entity divergence since the fork
        # started from tick-30 snapshot and ran 30 more ticks independently
        # (heartbeats + tension decay produce continuous updates).
        # If this assertion is ever flaky, it is a signal that the
        # simulation is overly deterministic between forks — report
        # upstream rather than weakening this test.
        assert diff.edge_diffs or diff.entity_diffs, (
            "fork and main produced byte-identical graphs after 30 "
            "divergent ticks — expected at least tension-decay drift"
        )

        main_world.cleanup()
        fork_world.cleanup()


def test_lightweight_branch_runs_consequence_query():
    from aisim.engine.event_bus import SimEvent

    with tempfile.TemporaryDirectory(prefix="aisim_e2e_lw_") as root:
        bm = open_branch_manager(root_dir=root)
        main = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/sanctions_cascade.yaml",
        )
        main_world = World.from_scenario(
            main.scenario_path, branch_manager=bm, branch_id=main.id,
        )
        main_world.quiet = True
        main_world.scenario.duration_ticks = 30
        main_world.run()

        with bm.lightweight_branch(parent_id=main.id, tick=15.0) as view:
            # Prove the view is a real GraphStore with edges loaded
            result = view._conn.execute(
                "MATCH ()-[r:TRADES_WITH]->() RETURN COUNT(r)"
            )
            assert result.has_next()
            count = int(result.get_next()[0])
            assert count >= 0  # schema valid; actual count scenario-dependent

        main_world.cleanup()
```

- [ ] **Step 11.2: Run it**

Run: `pytest tests/test_branching_integration.py -v`
Expected: 2 PASS.

- [ ] **Step 11.3: Commit**

```bash
git add tests/test_branching_integration.py
git commit -m "test(phase5): end-to-end branching integration test

Forks a running sanctions_cascade scenario at tick 30, runs the fork
forward 30 more ticks, and verifies compare_branches reports non-empty
divergence. Also covers the lightweight_branch context manager with a
live ConsequenceEngine-style query."
```

---

## Task 12: Final verification — full suite + leak check + demo

**Files:** none modified

### Steps

- [ ] **Step 12.1: Run the full test suite**

Run: `pytest -q 2>&1 | tail -10`
Expected: `359 + new tests, all pass`. Rough count: 359 (pre-Phase 5) + ~4 (ecs_snapshot) + 2 (checkpoint_writer) + 1 (temporal_view) + 10 (branch_manager) + 4 (branch_diff) + 2 (scenario) + 2 (world-branching) + 2 (api) + 2 (integration) = ~388 tests.

- [ ] **Step 12.2: Verify no new temp-dir leaks**

Run: `ls /tmp/aisim_* 2>/dev/null | wc -l && ls /tmp/aisim_* 2>/dev/null`
Expected: only pre-existing `.txt` log files (no unmanaged directories).

- [ ] **Step 12.3: Run the demo script to verify the CLI-level UX**

Run in a Python REPL:

```python
from aisim.api import (
    open_branch_manager, create_branch, compare_branches, list_branches,
)
from aisim.world import World
import tempfile

with tempfile.TemporaryDirectory(prefix="aisim_demo_") as root:
    bm = open_branch_manager(root_dir=root)
    main = bm.create_root_branch(
        name="main", scenario_path="scenarios/sanctions_cascade.yaml",
    )
    w = World.from_scenario(
        main.scenario_path, branch_manager=bm, branch_id=main.id,
    )
    w.quiet = True
    w.scenario.duration_ticks = 60
    w.run()

    fork = create_branch(bm, parent_id=main.id, fork_tick=30.0,
                         name="fork-a")
    fw = World.from_scenario(
        fork.scenario_path, branch_manager=bm, branch_id=fork.id,
    )
    fw.quiet = True
    fw.run_to(60.0)

    print(list_branches(bm))
    diff = compare_branches(bm, main.id, fork.id)
    print(f"Edge diffs: {len(diff.edge_diffs)}")
    print(f"Entity diffs: {len(diff.entity_diffs)}")

    w.cleanup(); fw.cleanup()
```

Expected output: non-zero edge_diffs or entity_diffs; two branches listed.

- [ ] **Step 12.4: Run the existing CLI back-compat check**

Run: `python -m aisim run scenarios/baseline.yaml 2>&1 | tail -5`
Expected: runs to completion, no "branch" related errors — proves the no-arg path is unchanged.

- [ ] **Step 12.5: Final merge commit (if working on a feature branch)**

```bash
git log --oneline main.. | head -20   # inspect commits
# user decides whether to merge now or wait
```

---

## Notes for the engineer

- **Dependency order**: Tasks 1-3 are independent and can be parallelized if using `subagent-driven-development`. Tasks 4-7 depend on 1-3. Task 8 is independent. Tasks 9-11 depend on 1-8. Task 12 is the gate.
- **Deviation from spec §7.2**: The spec lists `aisim/engine/event_stream.py` as modified with a `start_tick: float = 0.0` filter param. The plan instead puts the pruning logic inside `World._prune_events_before` (Task 9 Step 9.4d). Rationale: `EventStream` is a generic priority queue with no notion of "fork"; making World own the pruning keeps the dependency arrow one-way (World knows about branches; EventStream doesn't). Functionally equivalent. If a future caller needs pre-filtered construction, the param can be added then.
- **Running only the new tests** while iterating: `pytest tests/engine/test_ecs_snapshot.py tests/engine/test_branch_manager.py tests/engine/test_branch_diff.py tests/engine/test_temporal_view.py tests/engine/test_checkpoint_writer.py tests/test_scenario.py tests/test_api_branches.py tests/test_branching_integration.py -v`.
- **WorldState.iter_all_components**: Task 1 Step 1.4 adds this helper. If esper's internal attribute names shift between releases, the test in Step 1.5 fails fast with a clear traceback — prefer that over speculative `getattr` chains.
- **Kuzu dir opened twice**: `BranchManager.create_branch` opens the parent's Kuzu for read, then the engineer must ensure `parent_store.close()` runs before any concurrent consumer opens the same dir. The `try/finally` around `build_temporal_view` handles this.
- **Monotonic `last_tick`**: `update_last_tick` only increases. If a scenario re-runs, last_tick stays at the highest observed value — that's intentional (lets analysts see the "furthest forward" point a branch ever reached).
- **Registry corruption**: `_save_registry` writes `.tmp` then atomic-renames. If a crash happens mid-write, the old file is still intact. If `_load_registry` finds a corrupted JSON, it currently raises — by design; don't silently discard a branch registry on parse failure.
