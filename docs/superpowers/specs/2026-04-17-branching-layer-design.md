# Phase 5 — Branching Layer (Scenario Forking)

**Status:** Design approved; ready for implementation plan
**Date:** 2026-04-17
**Depends on:** Phase 4 (Temporal Layer) — merged to `main`
**Parent spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` § 7

## 1. Goal

Give AISim a git-like branching model over its Kuzu graph + Phase 4 temporal
layer, so analysts can:

- Fork the simulation at any past tick into a new independent timeline.
- Inject divergent events into the fork and run it forward without touching
  the parent.
- Spin up cheap, read-only "what if?" views for hypothetical consequence
  queries without persisting a full branch.
- Compare two branches and see where they diverged (entity component drift,
  edge structure drift, event counts).

Phase 4 gave us time travel (reconstruct the graph at tick T). Phase 5 gives
us alternate histories (reconstruct *and then diverge from* tick T).

## 2. Design Decisions

Six load-bearing decisions were made during brainstorming. Each is recorded
here with its rationale so future readers can evaluate edge cases without
re-deriving the choice.

### 2.1 Branch semantics — hybrid (persistent + lightweight)

- **Persistent branches** are full on-disk Kuzu directories. They can be run
  forward via a `World` instance, survive process restarts, and are registered
  in `branches.json`.
- **Lightweight branches** are transient `GraphStore` views materialized into
  a `TemporaryDirectory`. They auto-clean up on GC (Phase 4 mechanism). They
  are read-only in spirit (mutations stay local and vanish on cleanup).

Persistent is for "I want to run a real alternate trajectory"; lightweight
is for "I want to ask one consequence-cascade question and move on".

### 2.2 Main branch identity — git-like, main-as-label

No privileged branch in the data model. "main" is just the default name the
first branch gets. Any branch can fork any other. Any branch can be deleted
(subject to the children-first safety rule in §2.4).

`BranchManager` is the top-level object; `World` operates on a specific
`branch_id` and knows nothing about branch hierarchy.

### 2.3 Fork-from-past mechanics — temporal-view materialization

Forking at `fork_tick=T` uses Phase 4's `build_temporal_view(parent_store,
tick=T, dest_dir=...)` to reconstruct graph state at tick T into a new
persistent Kuzu directory. ECS component state is hydrated from the nearest
ECS checkpoint ≤ T (see §5).

We do **not** copy the parent's mutation log into the fork. The fork's
history starts empty: its graph reflects "state at fork_tick" and its log
accrues only its own post-fork mutations. This keeps the "each branch owns
its own history" invariant simple and avoids double-counting mutations in
`edge_history` queries.

### 2.4 Lifecycle — explicit delete only

Branches live until `delete_branch(id)`. No TTL, no LRU eviction, no disk
budget. `delete_branch` refuses to delete a branch that has children — the
analyst must delete children first. This matches `git branch -d` safety.

Lightweight branches are outside this model entirely; they auto-cleanup via
Phase 4's `TemporaryDirectory` finalizers.

### 2.5 Runtime per branch — independent World instance

Running a fork means constructing a fresh `World` pointed at the branch's
graph directory. The event stream is rebuilt from the branch's scenario
YAML (filtered to `time > fork_tick`). Heartbeats are re-registered.

Two branches running concurrently are simply two `World` instances with
separate state. Laptop memory budget comfortably holds 5-10 live Worlds; for
50+ forks the analyst runs them sequentially.

### 2.6 ECS component state — extend Phase 4 checkpoints

Phase 4 checkpoints only persist graph edges. To support fork-from-past for
entity components (`Economy.gdp`, `Military.strength`, etc.), checkpoints
are extended to also persist component state to a sibling Parquet file.

Fork precision for components is therefore "nearest checkpoint ≤ fork_tick"
(up to the checkpoint interval, default 30 ticks), while graph precision
remains exact-tick via mutation replay. This sub-interval ECS misalignment
is documented as a known MVP limitation.

## 3. Core Objects

```
BranchManager
  root_dir: Path                  # e.g. data/branches/
  metadata_path: Path             # branches.json
  create_root_branch(name, scenario_path) -> Branch
  create_branch(parent_id, fork_tick, name, scenario_overrides) -> Branch
  lightweight_branch(parent_id, tick) -> ContextManager[GraphStore]
  list_branches() -> list[BranchSummary]
  get_branch(branch_id) -> Branch
  delete_branch(branch_id) -> None
  compare_branches(a, b, tick=None) -> BranchDiff

Branch
  id: str                         # UUID, stable
  name: str                       # user label, mutable (unique per BranchManager)
  parent_id: str | None           # None for roots
  fork_tick: float                # where this branch forks from parent (0.0 for roots)
  last_tick: float                # highest tick reached by any World run on this branch
  created_at: datetime            # wall-clock
  graph_dir: Path                 # persistent Kuzu directory
  checkpoint_dir: Path            # Parquet checkpoints (graph + ECS)
  scenario_path: Path             # YAML used to construct this branch's World
  kind: Literal["persistent", "lightweight"]

BranchSummary                     # trimmed Branch for list_branches()
  id, name, parent_id, fork_tick, last_tick, created_at, kind

BranchDiff
  divergence_tick: float          # tick at which the branches parted ways:
                                  #   - same parent: max(a.fork_tick, b.fork_tick)
                                  #   - one is ancestor of other: the descendant's fork_tick
                                  #   - unrelated roots: 0.0
  compared_at_tick: float         # tick at which comparison was performed
                                  #   (min of a.last_tick, b.last_tick if tick=None)
  entity_diffs: list[EntityDiff]  # component-level drift
  edge_diffs: list[EdgeDiff]      # edge-level drift
  event_count_a: int
  event_count_b: int

EntityDiff
  eid: int
  component: str                  # e.g. "Economy"
  field: str                      # e.g. "gdp"
  value_a: float | str | bool | None
  value_b: float | str | bool | None
  delta: float | None             # value_b - value_a when both numeric

EdgeDiff
  edge_type: str                  # e.g. "TRADES_WITH"
  source_eid: int
  target_eid: int
  field: str | None               # None for add/remove, field name for update
  value_a: float | str | bool | None   # None if edge missing in A
  value_b: float | str | bool | None   # None if edge missing in B
```

## 4. Directory Layout

Persistent branches live under a configurable root (default `data/branches/`):

```
data/
  branches/
    branches.json                  # registry
    <main-uuid>/
      graph.kuzu/                  # Kuzu directory
      checkpoints/                 # Parquet files (edges + components)
      scenario.yaml                # frozen copy
    <fork-uuid>/
      graph.kuzu/
      checkpoints/
      scenario.yaml
```

`branches.json` is a simple JSON registry with one entry per persistent
branch:

```json
{
  "version": 1,
  "branches": [
    {
      "id": "a5c3...",
      "name": "main",
      "parent_id": null,
      "fork_tick": 0.0,
      "created_at": "2026-04-17T10:00:00Z",
      "kind": "persistent"
    },
    {
      "id": "b7d2...",
      "name": "taiwan-early-intervention",
      "parent_id": "a5c3...",
      "fork_tick": 100.0,
      "created_at": "2026-04-17T11:30:00Z",
      "kind": "persistent"
    }
  ]
}
```

Paths are derived from `root_dir / branch_id` so renaming the root is free.

## 5. ECS Checkpoint Format

Phase 4's `CheckpointWriter` is extended to persist component state alongside
edge state. Files share the same tick-based naming so pairing is trivial.

```
<checkpoint_dir>/
  edges_tick_0000000000.parquet        # existing (Phase 4)
  components_tick_0000000000.parquet   # new
  edges_tick_0000000030.parquet
  components_tick_0000000030.parquet
  ...
```

### 5.1 Parquet schema (long format)

| column     | type    | notes                                |
|------------|---------|--------------------------------------|
| eid        | int64   | entity id                            |
| component  | string  | e.g. `"Economy"`, `"Military"`       |
| field      | string  | e.g. `"gdp"`, `"strength"`           |
| value_num  | float64 | numeric value, nullable              |
| value_str  | string  | string value, nullable               |
| value_bool | boolean | bool value, nullable                 |
| tick       | float64 | checkpoint tick (redundant but cheap) |

Long format handles schema drift (new component types just add rows) and
avoids the sparsity of a wide table across ~60 distinct fields.

### 5.2 Size estimate

200 entities × ~60 component fields ≈ 12,000 rows per checkpoint. With
Snappy/ZSTD compression, ~100-200 KB per file. A 365-day scenario at
30-tick intervals contributes roughly 2.5 MB of component Parquets per
branch — negligible next to the graph Parquets.

### 5.3 Component registry

A module-level `_COMPONENT_REGISTRY: dict[str, type]` maps component class
name to class object, built once at module load by iterating
`aisim.components` exports. Unknown component names encountered during
`load()` are skipped with a warning — forward-compatible against someone
loading a checkpoint from a newer codebase.

### 5.4 MVP limitation — dict/list fields

Components with dict or list fields (e.g. `HistoricalContext.grievances:
dict[str, float]`) are skipped by `ecs_snapshot.write`. For Phase 5 these
fields are documented as "not roundtripped through forks"; if analyst
requests reveal they matter, a follow-up change JSON-encodes them into
`value_str`.

## 6. Data Flow

### 6.1 Creating a root branch

Default path — unchanged CLI:

```python
world = World.from_scenario("scenarios/baseline.yaml")
```

With an explicit manager:

```python
bm = BranchManager(root_dir="data/branches/")
main = bm.create_root_branch(name="main", scenario_path="scenarios/baseline.yaml")
world = World.from_scenario(main.scenario_path, branch_manager=bm, branch_id=main.id)
```

If no `branch_manager` is passed to `World.from_scenario`, World creates an
ephemeral `BranchManager` backed by a `TemporaryDirectory` and a root branch
called "main". Every existing test and the current CLI keep working.

### 6.2 Forking at a past tick

```python
fork = bm.create_branch(
    parent_id=main.id,
    fork_tick=100.0,
    name="taiwan-early-intervention",
    scenario_overrides={                      # optional
        "events": [{"tick": 101, "type": "diplomatic_intervention", ...}],
        "remove_events": ["retaliation_sanction"],
    },
)
```

`scenario_overrides` is a shallow-merged dict applied on top of the parent's
scenario YAML. Recognized keys:
- `events: list[dict]` — additional events appended to the parent's events list
- `remove_events: list[str]` — event `id`s (or types if no id) to strip
- `coefficients: dict[str, float]` — coefficient overrides (shallow-merged)
- `duration_ticks: int` — replaces parent's duration_ticks

Unknown keys are ignored with a warning; this keeps the override dict
forward-compatible without requiring schema changes for every new scenario
field.

Steps:
1. Allocate new UUID; create `<root>/<new-uuid>/{graph.kuzu, checkpoints,
   scenario.yaml}`.
2. Open parent's `GraphStore` read-only via its `graph_dir`.
3. `build_temporal_view(parent_store, tick=100.0, dest_dir=<new-uuid>/graph.kuzu)`.
4. Copy nearest `components_tick_<=100`.parquet from parent's checkpoint
   dir into new branch's checkpoint dir.
5. Write `scenario.yaml`: parent's scenario merged with `scenario_overrides`,
   plus `base_branch: <parent-uuid>` and `fork_from: 100.0`.
6. Append to `branches.json`.
7. Return `Branch` handle with `last_tick = fork_tick` (no run yet).

Running the fork:

```python
fork_world = World.from_scenario(
    fork.scenario_path, branch_manager=bm, branch_id=fork.id,
)
fork_world.run_to(200)
```

`World.__init__` detects `fork_from` in the scenario and calls
`ecs_snapshot.load(<fork_tick_parquet>, world_state)` to hydrate component
state. The event stream is constructed with `start_tick=fork_tick`, dropping
already-dispatched events. The clock starts at `fork_tick`.

### 6.3 Lightweight branch (hypothetical)

```python
with bm.lightweight_branch(parent_id=main.id, tick=100.0) as view_store:
    result = ConsequenceEngine(view_store).cascade(event=hypothetical)
# view_store auto-cleanup on exit
```

Internally a thin wrapper over `build_temporal_view(parent_store, tick,
dest_dir=None)`. No registry entry, no persistent dir.

### 6.4 Comparing branches

```python
diff = bm.compare_branches(main.id, fork.id, tick=150.0)
```

- `tick=None`: compare each branch at `min(a.last_tick, b.last_tick)`. Using
  the minimum avoids diffing a run-forward branch against a run-behind one
  at a tick that doesn't exist on one side.
- `tick=T`: materialize both branches at tick T via lightweight branches
  (`build_temporal_view(..., tick=T, dest_dir=None)`) and diff those views.

`compared_at_tick` on the returned `BranchDiff` records which tick was used
so the caller can always trace what was compared.

Diff algorithm (MVP): Python-side. Query both graphs for all entity
components + all structural edges, build dicts keyed by `(eid, component,
field)` and `(edge_type, src, tgt, field)`, subtract. Scales fine to 200
entities × 60 fields ≈ 12k component keys per branch. If scale bites us
later, switch to DuckDB JOIN over Parquet exports.

Branch's `last_tick` is maintained by `World` on every `run_to()` return —
the World updates the `Branch` object in memory and rewrites the registry
entry. Lightweight branches have `last_tick == fork_tick` by definition.

### 6.5 Deleting a branch

```python
bm.delete_branch(fork.id)
```

Refuses if any other branch lists this one as `parent_id` (would orphan
child history). Removes directory and registry entry on success.

### 6.6 Invariants

- Every persistent branch owns its own `graph.kuzu/` + `checkpoints/`.
- A fork's mutation log starts empty; its graph already reflects state at
  fork_tick. `edge_history(src, tgt)` on a fork only shows mutations from
  fork_tick onward — parent history is available by querying the parent
  branch directly.
- `fork_from` and `base_branch` are persisted in the fork's `scenario.yaml`
  so re-running a branch from disk is deterministic.
- "main" is a default label, not a schema privilege; the first root branch
  just happens to be named "main" by convention.

## 7. File Inventory

### 7.1 New files

| File | Purpose | Est. LOC |
|---|---|---|
| `aisim/engine/branch_manager.py` | `BranchManager`, `Branch`, `BranchSummary`, registry I/O | ~180 |
| `aisim/engine/branch_diff.py` | `BranchDiff`, `EntityDiff`, `EdgeDiff`, diff algorithm | ~120 |
| `aisim/engine/ecs_snapshot.py` | `write`, `load`, component registry | ~100 |
| `tests/engine/test_branch_manager.py` | Branch CRUD, registry persistence, scenario.yaml roundtrip | ~200 |
| `tests/engine/test_branch_diff.py` | Diff algorithm on synthetic branches | ~120 |
| `tests/engine/test_ecs_snapshot.py` | Component roundtrip, typed-column routing, unknown-component skip | ~100 |
| `tests/test_branching_integration.py` | End-to-end fork + divergent run + compare | ~150 |

### 7.2 Modified files

| File | Change |
|---|---|
| `aisim/engine/temporal_view.py` | Add `dest_dir: str \| None = None` param to `build_temporal_view` |
| `aisim/engine/checkpoint_writer.py` | `CheckpointWriter.write()` accepts optional `world_state`; when given, writes `components_tick_<T>.parquet` alongside edges. `CheckpointManager` gains component-file accessors. |
| `aisim/world.py` | `__init__` accepts `branch_manager` + `branch_id`; binds graph/checkpoint dirs to the branch; calls `ecs_snapshot.load` when `fork_from` is present in scenario; passes `world_state` to `CheckpointWriter.write` |
| `aisim/engine/event_stream.py` | `start_tick: float = 0.0` filter param — events with `time ≤ start_tick` dropped at construction |
| `aisim/scenario.py` | Parse optional `fork_from: float` and `base_branch: str` YAML fields; handle `scenario_overrides` merging |
| `aisim/api.py` | Expose `create_branch`, `list_branches`, `delete_branch`, `compare_branches` — thin wrappers |

## 8. Testing Strategy

### 8.1 Unit (fast)

**`test_branch_manager.py`**
- `create_branch` writes correct dir layout + registry row
- `delete_branch` refuses to delete a branch with children
- `lightweight_branch` context manager cleans up on exit
- Registry survives process restart (reload from `branches.json`)
- Branch names are unique per `BranchManager`; attempting to create a
  second branch with an existing name raises `BranchAlreadyExistsError`

**`test_branch_diff.py`**
- Identical branches → empty diff
- One edge added in B → appears in `edge_diffs`
- One component field drifted → appears in `entity_diffs`
- `divergence_tick` reported correctly
- `tick=None` case (branches at different ticks) compares their current states

**`test_ecs_snapshot.py`**
- Roundtrip: write 200 entities × 8 components → load → components deep-equal
- Typed-column routing (bool/int/float/str each land in the correct column)
- Unknown component type → load skips with warning
- Dict/list fields skipped with warning; documented limitation

### 8.2 Integration (slow, realistic)

**`test_branching_integration.py`**
- Run `sanctions_cascade.yaml` on "main" to tick 150.
- Fork "main" at tick 100 into "no-retaliation" with an override removing the
  retaliation event.
- Run fork to tick 150.
- Assert `compare_branches("main", "no-retaliation")` shows:
  - `divergence_tick >= 100`
  - At least one `TRADES_WITH.volume` entry in `edge_diffs`
  - At least one `Economy.gdp` entry in `entity_diffs` on the sanctioned target
- Lightweight variant: `with bm.lightweight_branch("main", tick=100):` →
  run `ConsequenceEngine.cascade(hypothetical)` → verify consequences
  returned; verify temp dir cleaned up after context exit.

### 8.3 Regression

All 359 existing tests pass unchanged. Back-compat path (no
`branch_manager` argument to World) is exercised by every existing test.

### 8.4 Leak check

`ls /tmp/aisim_*` after full suite shows no new directories (current
baseline: only `.txt` log files).

## 9. Exit Criteria

1. All new tests pass.
2. Full suite green (≥ 365 tests total).
3. Zero temp-dir leaks after full suite.
4. `python -m aisim run scenarios/baseline.yaml` works unchanged (no
   `branch_manager` argument; auto-creates ephemeral manager).
5. End-to-end demo runs in Python REPL:
   ```python
   from aisim.api import run, create_branch, run_branch, compare_branches
   main = run("scenarios/sanctions_cascade.yaml", duration_ticks=150)
   fork = create_branch(
       main, fork_tick=100.0, name="no-retaliation",
       scenario_overrides={"remove_events": ["retaliation_sanction"]},
   )
   run_branch(fork, duration_ticks=150)
   diff = compare_branches(main, fork)
   assert diff.edge_diffs
   ```

## 10. Out of Scope for Phase 5

Explicitly deferred — document in the spec, track in brain if/when actually
requested:

- Branch rename (`bm.rename_branch(id, new_name)`)
- Pinning, TTL, LRU eviction, disk-budget policies (Q4 = A)
- Dict/list component field snapshots in Parquet
- Sub-checkpoint-interval ECS precision (e.g. per-event component mutation
  log)
- Dashboard UI for branches (Phase 7)
- Cross-branch cherry-pick / merge (not in the parent spec at all)
- Persistent event queue "close laptop and resume" semantics (Q5 = A)

## 11. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `build_temporal_view` with `dest_dir` breaks lightweight callers | Default `dest_dir=None` keeps current behavior byte-for-byte; add new tests covering both paths |
| Component Parquet schema drift between versions | Long format + unknown-component skip-with-warning gives forward compatibility; schema version in file metadata optional |
| Registry `branches.json` corrupted by partial write | Write to `.tmp` then atomic rename; on read-failure, refuse to start rather than silently losing branches |
| Deep fork chain causes temporal-view replay blow-up | Fork tick uses parent's Kuzu state directly; replays only the parent's OWN mutation log (bounded by checkpoint interval). No transitive replay through grandparents. |
| ECS snapshot precision mismatch (graph exact-tick vs components at nearest checkpoint) | Documented limitation; `BranchDiff` results at least as accurate as checkpoint interval. |

## 12. Rollout

One feature branch, merged to `main` when exit criteria pass. No feature
flag — back-compat path (no branch_manager arg) means existing callers are
untouched; new callers opt in.
