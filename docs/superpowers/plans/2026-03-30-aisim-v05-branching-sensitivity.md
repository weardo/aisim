# AISim V0.5 — Branching, Monte Carlo Sensitivity, Python API

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add state branching (fork simulation from any point), Monte Carlo sensitivity analysis (perturb parameters, run N times, measure variance), and stabilize the Python API. This completes the "scenario exploration" vision from the spec.

**Architecture:** State snapshots using `copy.deepcopy` of WorldState (simple, correct for V0.5 — pyrsistent optimization deferred to when profiling demands it). Sensitivity analysis runs N copies of the simulation with perturbed parameters. Python API provides a clean `aisim.run()` / `aisim.Result` interface.

**Tech Stack:** Existing V0.4 stack. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-03-29-aisim-world-simulator-design.md` — Sections 5 (State Management), 8 (Sensitivity), 10 (Python API)

---

## File Structure

```
aisim/
├── aisim/
│   ├── engine/
│   │   └── state.py            # NEW: StateSnapshot, branch/restore/diff
│   ├── analysis/
│   │   └── sensitivity.py      # NEW: Monte Carlo sensitivity analysis
│   ├── api.py                  # NEW: clean public API (run, Result)
│   └── world.py                # MODIFY: snapshot/branch support
├── tests/
│   ├── engine/
│   │   └── test_state.py       # NEW
│   ├── analysis/
│   │   └── test_sensitivity.py # NEW
│   └── test_api.py             # NEW
```

---

### Task 1: State Snapshots and Branching

**Files:**
- Create: `aisim/engine/state.py`
- Create: `tests/engine/test_state.py`

- [ ] **Step 1: Write failing tests**

`tests/engine/test_state.py`:
```python
from aisim.engine.ecs import WorldState
from aisim.engine.state import snapshot_world, restore_world, diff_snapshots
from aisim.components.economy import Economy


def test_snapshot_captures_state():
    ws = WorldState()
    ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                             trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    assert snap[0]["Economy"]["gdp"] == 25e12


def test_snapshot_is_independent():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                   trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    # Mutate original
    ws.get_component(eid, Economy).gdp = 30e12
    # Snapshot unchanged
    assert snap[eid]["Economy"]["gdp"] == 25e12


def test_restore_world():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                   trade_balance=-500e9, debt_to_gdp=1.2))
    snap = snapshot_world(ws)
    ws.get_component(eid, Economy).gdp = 30e12
    restore_world(ws, snap)
    assert ws.get_component(eid, Economy).gdp == 25e12


def test_diff_snapshots():
    snap1 = {0: {"Economy": {"gdp": 25e12, "inflation": 0.03}}}
    snap2 = {0: {"Economy": {"gdp": 24e12, "inflation": 0.03}}}
    diffs = diff_snapshots(snap1, snap2)
    assert len(diffs) == 1
    assert diffs[0]["entity_id"] == 0
    assert diffs[0]["field"] == "gdp"
    assert diffs[0]["old"] == 25e12
    assert diffs[0]["new"] == 24e12


def test_diff_no_changes():
    snap = {0: {"Economy": {"gdp": 25e12}}}
    diffs = diff_snapshots(snap, snap)
    assert len(diffs) == 0
```

- [ ] **Step 2: Implement state management**

`aisim/engine/state.py`:
```python
from __future__ import annotations

import copy
from dataclasses import fields, asdict
from typing import Any

from aisim.engine.ecs import WorldState

# Snapshot format: {entity_id: {ComponentName: {field: value, ...}, ...}, ...}
Snapshot = dict[int, dict[str, dict[str, Any]]]


def snapshot_world(world: WorldState) -> Snapshot:
    """Capture full world state as a nested dict (deep copy)."""
    snap: Snapshot = {}
    world._activate()
    import esper
    for eid in list(esper._entities.keys()):
        snap[eid] = {}
        for comp_type, comp in esper._entities[eid].items():
            comp_name = comp_type.__name__
            try:
                snap[eid][comp_name] = {f.name: copy.deepcopy(getattr(comp, f.name))
                                         for f in fields(comp)}
            except TypeError:
                # Not a dataclass, skip
                pass
    return snap


def restore_world(world: WorldState, snap: Snapshot) -> None:
    """Restore world state from a snapshot."""
    world._activate()
    import esper
    for eid, components in snap.items():
        for comp_name, field_values in components.items():
            for comp_type, comp in esper._entities.get(eid, {}).items():
                if comp_type.__name__ == comp_name:
                    for fname, fval in field_values.items():
                        setattr(comp, fname, copy.deepcopy(fval))
                    break


def diff_snapshots(snap1: Snapshot, snap2: Snapshot) -> list[dict[str, Any]]:
    """Compare two snapshots. Returns list of changed fields."""
    diffs: list[dict[str, Any]] = []
    all_eids = set(snap1.keys()) | set(snap2.keys())
    for eid in all_eids:
        comps1 = snap1.get(eid, {})
        comps2 = snap2.get(eid, {})
        for comp_name in set(comps1.keys()) | set(comps2.keys()):
            fields1 = comps1.get(comp_name, {})
            fields2 = comps2.get(comp_name, {})
            for fname in set(fields1.keys()) | set(fields2.keys()):
                v1 = fields1.get(fname)
                v2 = fields2.get(fname)
                if v1 != v2:
                    diffs.append({
                        "entity_id": eid,
                        "component": comp_name,
                        "field": fname,
                        "old": v1,
                        "new": v2,
                    })
    return diffs
```

NOTE: `snapshot_world` accesses esper internals (`esper._entities`). This is necessary because esper v3.7's module-level API doesn't expose a "list all entities" method. The WorldState's `_activate()` ensures the right context is active.

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/engine/test_state.py -v`
Commit: `git commit -m "feat: state snapshots with snapshot/restore/diff"`

---

### Task 2: Monte Carlo Sensitivity Analysis

**Files:**
- Create: `aisim/analysis/sensitivity.py`
- Create: `tests/analysis/test_sensitivity.py`

- [ ] **Step 1: Write failing tests**

`tests/analysis/test_sensitivity.py`:
```python
from aisim.analysis.sensitivity import sensitivity_analysis, SensitivityReport


def test_sensitivity_analysis_runs():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=3,
        perturbation=0.2,
        ticks=30,
    )
    assert isinstance(report, SensitivityReport)
    assert report.parameter == "usa.behavior.aggression"
    assert report.n_runs == 3
    assert len(report.outcomes) == 3


def test_sensitivity_reports_variance():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=5,
        perturbation=0.3,
        ticks=30,
    )
    # With perturbation, outcomes should vary (unless parameter has no effect)
    assert report.variance >= 0
    assert report.outcome_range[0] <= report.outcome_range[1]


def test_sensitivity_report_summary():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="russia.behavior.aggression",
        n_runs=3,
        perturbation=0.2,
        ticks=30,
    )
    summary = report.summary()
    assert "russia.behavior.aggression" in summary
```

- [ ] **Step 2: Implement sensitivity analysis**

`aisim/analysis/sensitivity.py`:
```python
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from aisim.components.economy import Economy
from aisim.world import World


@dataclass
class SensitivityReport:
    parameter: str
    n_runs: int
    perturbation: float
    outcomes: list[dict[str, float]] = field(default_factory=list)
    outcome_range: tuple[float, float] = (0.0, 0.0)
    variance: float = 0.0
    sensitive: bool = False

    def summary(self) -> str:
        lines = [
            f"Sensitivity: {self.parameter}",
            f"  Runs: {self.n_runs}, Perturbation: ±{self.perturbation:.0%}",
            f"  Outcome range: {self.outcome_range[0]:.2e} — {self.outcome_range[1]:.2e}",
            f"  Variance: {self.variance:.2e}",
            f"  Sensitive: {self.sensitive}",
        ]
        return "\n".join(lines)


def sensitivity_analysis(
    scenario_path: str,
    parameter: str,
    n_runs: int = 20,
    perturbation: float = 0.1,
    ticks: int = 365,
    target_entity: str | None = None,
    target_field: str = "gdp",
) -> SensitivityReport:
    """Run N simulations with a perturbed parameter, measure outcome variance.

    Parameter format: "entity_name.component.field" e.g. "russia.behavior.aggression"
    """
    entity_name, comp_field = parameter.split(".", 1)
    outcomes: list[dict[str, float]] = []

    for i in range(n_runs):
        world = World.from_scenario(scenario_path)
        world.quiet = True
        world.scenario.duration_ticks = ticks

        # Apply perturbation
        eid = world.registry.id_of(entity_name)
        _apply_perturbation(world, eid, comp_field, perturbation)

        world.run()

        # Measure outcome — GDP of target entity (or the perturbed entity)
        measure_name = target_entity or entity_name
        measure_id = world.registry.id_of(measure_name)
        econ = world.state.get_component(measure_id, Economy)
        outcome = {"gdp": econ.gdp if econ else 0.0}
        outcomes.append(outcome)

    # Compute statistics
    gdp_values = [o["gdp"] for o in outcomes]
    mean = sum(gdp_values) / len(gdp_values) if gdp_values else 0
    variance = sum((v - mean) ** 2 for v in gdp_values) / len(gdp_values) if gdp_values else 0
    lo = min(gdp_values) if gdp_values else 0
    hi = max(gdp_values) if gdp_values else 0

    return SensitivityReport(
        parameter=parameter,
        n_runs=n_runs,
        perturbation=perturbation,
        outcomes=outcomes,
        outcome_range=(lo, hi),
        variance=variance,
        sensitive=variance > (mean * 0.01) ** 2 if mean else False,
    )


def _apply_perturbation(world: World, eid: int, comp_field: str, perturbation: float) -> None:
    """Perturb a component field by a random factor within ±perturbation."""
    parts = comp_field.split(".")
    if len(parts) != 2:
        return
    comp_name, field_name = parts

    # Find the component by name
    from aisim.components.behavior import BehaviorProfile
    from aisim.components.economy import Economy
    from aisim.components.diplomacy import Diplomacy

    comp_map = {
        "behavior": BehaviorProfile,
        "economy": Economy,
        "diplomacy": Diplomacy,
    }
    comp_type = comp_map.get(comp_name)
    if comp_type is None:
        return

    comp = world.state.get_component(eid, comp_type)
    if comp is None:
        return

    current = getattr(comp, field_name, None)
    if current is None or not isinstance(current, (int, float)):
        return

    factor = 1.0 + random.uniform(-perturbation, perturbation)
    new_val = current * factor

    # Clamp behavior fields to [0, 1]
    if comp_name == "behavior":
        new_val = max(0.0, min(1.0, new_val))

    setattr(comp, field_name, new_val)
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/analysis/test_sensitivity.py -v`
Commit: `git commit -m "feat: Monte Carlo sensitivity analysis with parameter perturbation"`

---

### Task 3: Python API

**Files:**
- Create: `aisim/api.py`
- Create: `tests/test_api.py`

- [ ] **Step 1: Write failing tests**

`tests/test_api.py`:
```python
from aisim.api import run, Result


def test_api_run_returns_result():
    result = run("scenarios/baseline.yaml", ticks=30)
    assert isinstance(result, Result)


def test_result_entity_gdp():
    result = run("scenarios/baseline.yaml", ticks=30)
    usa_gdp = result.entity("usa").field("economy.gdp")
    assert usa_gdp > 0


def test_result_nation_names():
    result = run("scenarios/sanctions_cascade.yaml", ticks=30)
    assert "usa" in result.nation_names
    assert "russia" in result.nation_names
    assert len(result.nation_names) == 30


def test_result_provenance():
    result = run("scenarios/sanctions_cascade.yaml", ticks=60)
    recent = result.provenance(field="gdp", n=5)
    assert len(recent) > 0


def test_result_sensitivity():
    report = result_sensitivity(
        "scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=3, ticks=30,
    )
    assert report.n_runs == 3


# Import at module level for the sensitivity test
from aisim.api import sensitivity as result_sensitivity
```

- [ ] **Step 2: Implement API**

`aisim/api.py`:
```python
"""AISim public Python API.

Usage:
    from aisim.api import run, sensitivity

    result = run("scenarios/sanctions_cascade.yaml", ticks=60)
    result.entity("russia").field("economy.gdp")
    result.provenance(field="gdp", n=10)

    report = sensitivity("scenarios/baseline.yaml", "usa.behavior.aggression", n_runs=10)
    print(report.summary())
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.engine.event_bus import StateChange
from aisim.world import World
from aisim.analysis.sensitivity import sensitivity_analysis, SensitivityReport


@dataclass
class EntityResult:
    """Query interface for a single entity's final state."""
    _world: World
    _entity_id: int
    _name: str

    def field(self, path: str) -> Any:
        """Get a field value. Path format: 'economy.gdp', 'behavior.aggression'."""
        comp_name, field_name = path.split(".", 1)
        comp_map = {"economy": Economy, "diplomacy": Diplomacy, "behavior": BehaviorProfile}
        comp_type = comp_map.get(comp_name)
        if comp_type is None:
            return None
        comp = self._world.state.get_component(self._entity_id, comp_type)
        if comp is None:
            return None
        return getattr(comp, field_name, None)


class Result:
    """Simulation result with query interface."""

    def __init__(self, world: World) -> None:
        self._world = world

    @property
    def nation_names(self) -> list[str]:
        return self._world.nation_names

    def entity(self, name: str) -> EntityResult:
        eid = self._world.registry.id_of(name)
        return EntityResult(_world=self._world, _entity_id=eid, _name=name)

    def provenance(self, entity_id: int | None = None, field: str | None = None,
                   n: int = 10) -> list[StateChange]:
        return self._world.provenance.query_recent(entity_id=entity_id, field=field, n=n)


def run(
    scenario_path: str,
    ticks: int | None = None,
    output_path: str | None = None,
    parquet_dir: str | None = None,
) -> Result:
    """Run a simulation scenario and return a Result object."""
    world = World.from_scenario(scenario_path, output_path=output_path, parquet_dir=parquet_dir)
    if ticks:
        world.scenario.duration_ticks = ticks
    world.quiet = True
    world.run()
    return Result(world)


def sensitivity(
    scenario_path: str,
    parameter: str,
    n_runs: int = 20,
    perturbation: float = 0.1,
    ticks: int = 365,
) -> SensitivityReport:
    """Run Monte Carlo sensitivity analysis."""
    return sensitivity_analysis(
        scenario_path=scenario_path,
        parameter=parameter,
        n_runs=n_runs,
        perturbation=perturbation,
        ticks=ticks,
    )
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/test_api.py -v`
Commit: `git commit -m "feat: public Python API with run(), Result, and sensitivity()"`

---

### Task 4: CLI Integration + Final

**Files:**
- Modify: `aisim/cli.py` — add `--sensitivity` flag to run subcommand
- Modify: `aisim/__init__.py` — re-export API

- [ ] **Step 1: Add sensitivity to CLI**

Add to run subcommand in `aisim/cli.py`:
```python
run_parser.add_argument("--sensitivity", help="Run sensitivity analysis on parameter (e.g. russia.behavior.aggression)")
run_parser.add_argument("--runs", type=int, default=10, help="Number of Monte Carlo runs for sensitivity")
```

In `_cmd_run`, after normal run, if `args.sensitivity`:
```python
if args.sensitivity:
    from aisim.analysis.sensitivity import sensitivity_analysis
    report = sensitivity_analysis(
        scenario_path=args.scenario,
        parameter=args.sensitivity,
        n_runs=args.runs,
        ticks=world.scenario.duration_ticks,
    )
    print(f"\n{report.summary()}")
```

- [ ] **Step 2: Update `aisim/__init__.py`**

```python
"""AISim — World Scenario Explorer."""

__version__ = "0.5.0"

from aisim.api import run, sensitivity, Result

__all__ = ["run", "sensitivity", "Result", "__version__"]
```

- [ ] **Step 3: Run full test suite**

Run: `.venv/bin/pytest -v`
Run: `.venv/bin/python -m aisim run scenarios/baseline.yaml --ticks 30 -q --sensitivity russia.behavior.aggression --runs 3`

- [ ] **Step 4: Commit and tag**

Commit: `git commit -m "feat: CLI sensitivity flag and public API re-exports"`
Tag: `git tag v0.5.0`
