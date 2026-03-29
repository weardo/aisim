# AISim V0.1 — Core Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the minimum working world simulator — 2 nations with an economy, a trade dependency, a sanction event, and ODE-driven GDP updates — that prints state changes to terminal each tick.

**Architecture:** SimPy drives an event-driven clock. esper provides ECS for entity/component storage. A 3-phase tick processor (discrete events → ODE continuous updates → threshold resolution) propagates changes. An Economics domain implements Cobb-Douglas GDP with trade dependency effects. NetworkX models the dependency graph between entities.

**Tech Stack:** Python 3.11+, esper, NetworkX, scipy, Pydantic, pytest

**Note:** The spec lists SimPy as the clock. V0.1 uses a custom lightweight heapq-based clock (~40 lines) instead. SimPy's value is as a deterministic priority heap queue — our custom implementation provides identical semantics without the process/generator overhead we don't use. SimPy can be swapped in later if its conditional event features (AnyOf/AllOf) become needed.

**Spec:** `docs/superpowers/specs/2026-03-29-aisim-world-simulator-design.md`

---

## File Structure

```
aisim/
├── aisim/
│   ├── __init__.py                 # Package marker + version
│   ├── engine/
│   │   ├── __init__.py             # Re-exports core engine types
│   │   ├── clock.py                # SimulationClock: SimPy wrapper for event scheduling
│   │   ├── ecs.py                  # EntityRegistry + WorldState: esper wrapper
│   │   ├── event_bus.py            # SimEvent, StateChange, EventBus
│   │   ├── graph.py                # DependencyGraph: NetworkX wrapper + transfer functions
│   │   └── propagation.py         # TickProcessor: 3-phase tick orchestration + bounds
│   ├── components/
│   │   ├── __init__.py             # Re-exports all component types
│   │   ├── economy.py              # Economy dataclass
│   │   └── relationships.py        # TradeRelationship dataclass
│   ├── domains/
│   │   ├── __init__.py             # Re-exports domain types
│   │   ├── base.py                 # Domain protocol definition
│   │   └── economics.py            # EconomicsDomain: GDP ODE, sanction handling
│   └── world.py                    # World: wires everything, run loop, terminal output
├── tests/
│   ├── __init__.py
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── test_clock.py
│   │   ├── test_ecs.py
│   │   ├── test_event_bus.py
│   │   ├── test_graph.py
│   │   └── test_propagation.py
│   ├── domains/
│   │   ├── __init__.py
│   │   └── test_economics.py
│   └── test_integration.py
└── pyproject.toml
```

---

### Task 1: Project Scaffolding

**Files:**
- Create: `pyproject.toml`
- Create: `aisim/__init__.py`
- Create: all `__init__.py` files for subpackages
- Create: `tests/__init__.py` and test subpackage `__init__.py` files

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "aisim"
version = "0.1.0"
description = "World scenario explorer — computational engine for modeling real-world interdependencies"
requires-python = ">=3.11"
dependencies = [
    "esper>=3.0",
    "networkx>=3.0",
    "scipy>=1.11",
    "pydantic>=2.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
]

[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.build_meta"

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Create package structure**

Create all `__init__.py` files. Only the top-level one has content:

`aisim/__init__.py`:
```python
"""AISim — World Scenario Explorer."""

__version__ = "0.1.0"
```

All other `__init__.py` files (`aisim/engine/__init__.py`, `aisim/components/__init__.py`, `aisim/domains/__init__.py`, `tests/__init__.py`, `tests/engine/__init__.py`, `tests/domains/__init__.py`) are empty files.

- [ ] **Step 3: Install and verify**

Run: `cd /home/astra/aisim && pip install -e ".[dev]"`
Expected: Successful installation with all dependencies

- [ ] **Step 4: Verify pytest runs**

Run: `pytest --co`
Expected: "no tests ran" (no test files yet), exit code 5 (no tests collected)

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml aisim/ tests/
git commit -m "feat: project scaffolding with dependencies"
```

---

### Task 2: Economy and TradeRelationship Components

**Files:**
- Create: `aisim/components/economy.py`
- Create: `aisim/components/relationships.py`
- Create: `tests/engine/test_ecs.py` (just component tests for now)

- [ ] **Step 1: Write failing tests for Economy component**

`tests/engine/test_ecs.py`:
```python
from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.components.relationships import TradeRelationship


def test_economy_creation():
    e = Economy(
        gdp=25e12,
        inflation=0.03,
        unemployment=0.04,
        trade_balance=-500e9,
        debt_to_gdp=1.2,
    )
    assert e.gdp == 25e12
    assert e.inflation == 0.03


def test_economy_bounds_defined():
    assert "gdp" in ECONOMY_BOUNDS
    assert ECONOMY_BOUNDS["gdp"] == (0, 200e12)
    assert ECONOMY_BOUNDS["inflation"] == (-0.5, 10.0)
    assert ECONOMY_BOUNDS["unemployment"] == (0.0, 1.0)


def test_trade_relationship_creation():
    tr = TradeRelationship(
        parties=[0, 1],
        volume=700e9,
        tariff_rate=0.15,
        dependency_score=0.3,
    )
    assert tr.volume == 700e9
    assert tr.parties == [0, 1]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_ecs.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement Economy component**

`aisim/components/economy.py`:
```python
from dataclasses import dataclass


@dataclass
class Economy:
    gdp: float
    inflation: float
    unemployment: float
    trade_balance: float
    debt_to_gdp: float


ECONOMY_BOUNDS: dict[str, tuple[float, float]] = {
    "gdp": (0, 200e12),
    "inflation": (-0.5, 10.0),
    "unemployment": (0.0, 1.0),
    "trade_balance": (-50e12, 50e12),
    "debt_to_gdp": (0.0, 10.0),
}
```

- [ ] **Step 4: Implement TradeRelationship component**

`aisim/components/relationships.py`:
```python
from dataclasses import dataclass


@dataclass
class TradeRelationship:
    parties: list[int]
    volume: float
    tariff_rate: float
    dependency_score: float
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/engine/test_ecs.py -v`
Expected: 3 passed

- [ ] **Step 6: Commit**

```bash
git add aisim/components/ tests/engine/test_ecs.py
git commit -m "feat: Economy and TradeRelationship components with bounds"
```

---

### Task 3: Entity Registry

**Files:**
- Create: `aisim/engine/ecs.py`
- Modify: `tests/engine/test_ecs.py` — append registry tests

- [ ] **Step 1: Write failing tests for EntityRegistry**

Append to `tests/engine/test_ecs.py`:
```python
from aisim.engine.ecs import EntityRegistry


def test_registry_register_and_lookup():
    reg = EntityRegistry()
    usa_id = reg.register("usa")
    russia_id = reg.register("russia")
    assert usa_id != russia_id
    assert reg.id_of("usa") == usa_id
    assert reg.name_of(usa_id) == "usa"


def test_registry_duplicate_name_raises():
    reg = EntityRegistry()
    reg.register("usa")
    try:
        reg.register("usa")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass


def test_registry_unknown_name_raises():
    reg = EntityRegistry()
    try:
        reg.id_of("nonexistent")
        assert False, "Should have raised KeyError"
    except KeyError:
        pass


def test_registry_unknown_id_raises():
    reg = EntityRegistry()
    try:
        reg.name_of(999)
        assert False, "Should have raised KeyError"
    except KeyError:
        pass
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_ecs.py::test_registry_register_and_lookup -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement EntityRegistry**

`aisim/engine/ecs.py`:
```python
import esper


class EntityRegistry:
    """Bidirectional mapping between entity string names and integer IDs."""

    def __init__(self) -> None:
        self._name_to_id: dict[str, int] = {}
        self._id_to_name: dict[int, str] = {}
        self._next_id: int = 0

    def register(self, name: str) -> int:
        if name in self._name_to_id:
            raise ValueError(f"Entity '{name}' already registered")
        entity_id = self._next_id
        self._next_id += 1
        self._name_to_id[name] = entity_id
        self._id_to_name[entity_id] = name
        return entity_id

    def id_of(self, name: str) -> int:
        if name not in self._name_to_id:
            raise KeyError(f"Unknown entity name: '{name}'")
        return self._name_to_id[name]

    def name_of(self, entity_id: int) -> str:
        if entity_id not in self._id_to_name:
            raise KeyError(f"Unknown entity ID: {entity_id}")
        return self._id_to_name[entity_id]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_ecs.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/ecs.py tests/engine/test_ecs.py
git commit -m "feat: EntityRegistry with bidirectional name/ID lookup"
```

---

### Task 4: WorldState (esper wrapper)

**Files:**
- Modify: `aisim/engine/ecs.py` — add WorldState class
- Modify: `tests/engine/test_ecs.py` — add WorldState tests

- [ ] **Step 1: Write failing tests for WorldState**

Append to `tests/engine/test_ecs.py`:
```python
from aisim.engine.ecs import WorldState
from aisim.components.economy import Economy


def test_world_state_create_entity():
    ws = WorldState()
    eid = ws.create_entity()
    assert isinstance(eid, int)


def test_world_state_add_and_get_component():
    ws = WorldState()
    eid = ws.create_entity()
    econ = Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                   trade_balance=-500e9, debt_to_gdp=1.2)
    ws.add_component(eid, econ)
    result = ws.get_component(eid, Economy)
    assert result.gdp == 25e12


def test_world_state_get_missing_component_returns_none():
    ws = WorldState()
    eid = ws.create_entity()
    result = ws.get_component(eid, Economy)
    assert result is None


def test_world_state_query_entities_with_component():
    ws = WorldState()
    e1 = ws.create_entity()
    e2 = ws.create_entity()
    econ = Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                   trade_balance=-500e9, debt_to_gdp=1.2)
    ws.add_component(e1, econ)
    results = list(ws.get_entities_with(Economy))
    assert len(results) == 1
    assert results[0][0] == e1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_ecs.py::test_world_state_create_entity -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement WorldState**

Add to `aisim/engine/ecs.py`:
```python
class WorldState:
    """Wraps esper.World for entity-component storage."""

    def __init__(self) -> None:
        self._world = esper.World()

    def create_entity(self, *components: object, entity_id: int | None = None) -> int:
        """Create an entity. If entity_id is provided, ensures esper uses that ID."""
        eid = self._world.create_entity(*components)
        if entity_id is not None and eid != entity_id:
            raise RuntimeError(
                f"Entity ID mismatch: registry assigned {entity_id} but esper assigned {eid}. "
                "Entities must be created in registry order."
            )
        return eid

    def add_component(self, entity_id: int, component: object) -> None:
        self._world.add_component(entity_id, component)

    def get_component(self, entity_id: int, component_type: type) -> object | None:
        try:
            return self._world.component_for_entity(entity_id, component_type)
        except KeyError:
            return None

    def get_entities_with(self, *component_types: type):
        """Yield (entity_id, (components...)) for entities having all given component types."""
        yield from self._world.get_components(*component_types)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_ecs.py -v`
Expected: 11 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/ecs.py tests/engine/test_ecs.py
git commit -m "feat: WorldState wrapping esper for entity-component storage"
```

---

### Task 5: SimEvent, StateChange, and EventBus

**Files:**
- Create: `aisim/engine/event_bus.py`
- Create: `tests/engine/test_event_bus.py`

- [ ] **Step 1: Write failing tests for event types and bus**

`tests/engine/test_event_bus.py`:
```python
from aisim.engine.event_bus import SimEvent, StateChange, EventBus


def test_sim_event_creation():
    event = SimEvent(
        time=10.0,
        priority=1,
        event_type="sanction_imposed",
        source=0,
        target=1,
        payload={"severity": "heavy"},
        caused_by=[],
    )
    assert event.time == 10.0
    assert event.event_type == "sanction_imposed"


def test_state_change_creation():
    sc = StateChange(
        tick=10.0,
        entity_id=0,
        component="Economy",
        field="gdp",
        old_value=25e12,
        new_value=24e12,
        domain="economics",
        trigger="event:sanction_imposed",
        caused_by=[],
    )
    assert sc.new_value == 24e12


def test_event_bus_subscribe_and_publish():
    bus = EventBus()
    received = []

    def handler(event: SimEvent):
        received.append(event)

    bus.subscribe("sanction_imposed", handler)
    event = SimEvent(
        time=10.0, priority=1, event_type="sanction_imposed",
        source=0, target=1, payload={}, caused_by=[],
    )
    bus.publish(event)
    assert len(received) == 1
    assert received[0].event_type == "sanction_imposed"


def test_event_bus_no_subscriber_no_error():
    bus = EventBus()
    event = SimEvent(
        time=10.0, priority=1, event_type="unknown_event",
        source=0, target=None, payload={}, caused_by=[],
    )
    bus.publish(event)  # should not raise


def test_event_bus_multiple_subscribers():
    bus = EventBus()
    received_a = []
    received_b = []
    bus.subscribe("war_declared", lambda e: received_a.append(e))
    bus.subscribe("war_declared", lambda e: received_b.append(e))
    event = SimEvent(
        time=5.0, priority=0, event_type="war_declared",
        source=0, target=1, payload={}, caused_by=[],
    )
    bus.publish(event)
    assert len(received_a) == 1
    assert len(received_b) == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_event_bus.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement event types and EventBus**

`aisim/engine/event_bus.py`:
```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class SimEvent:
    time: float
    priority: int  # 0=urgent, 1=normal, 2=low (heartbeat)
    event_type: str
    source: int
    target: int | None
    payload: dict[str, Any]
    caused_by: list[str] = field(default_factory=list)


@dataclass
class StateChange:
    tick: float
    entity_id: int
    component: str
    field: str
    old_value: Any
    new_value: Any
    domain: str
    trigger: str
    caused_by: list[str] = field(default_factory=list)


EventHandler = Callable[[SimEvent], None]


class EventBus:
    """Publish-subscribe event bus for discrete simulation events."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = {}

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)

    def publish(self, event: SimEvent) -> None:
        for handler in self._subscribers.get(event.event_type, []):
            handler(event)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_event_bus.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/event_bus.py tests/engine/test_event_bus.py
git commit -m "feat: SimEvent, StateChange, and EventBus"
```

---

### Task 6: SimulationClock

**Files:**
- Create: `aisim/engine/clock.py`
- Create: `tests/engine/test_clock.py`

- [ ] **Step 1: Write failing tests for clock**

`tests/engine/test_clock.py`:
```python
from aisim.engine.clock import SimulationClock


def test_clock_initial_time():
    clock = SimulationClock()
    assert clock.now == 0.0


def test_clock_schedule_and_advance():
    clock = SimulationClock()
    processed = []

    def callback(time):
        processed.append(time)

    clock.schedule(5.0, priority=1, callback=callback)
    clock.schedule(3.0, priority=1, callback=callback)
    clock.advance_to(6.0)

    assert processed == [3.0, 5.0]
    assert clock.now == 6.0


def test_clock_priority_ordering():
    """Events at the same time process in priority order (lower = higher priority)."""
    clock = SimulationClock()
    order = []

    clock.schedule(5.0, priority=2, callback=lambda t: order.append("heartbeat"))
    clock.schedule(5.0, priority=1, callback=lambda t: order.append("event"))
    clock.schedule(5.0, priority=0, callback=lambda t: order.append("urgent"))
    clock.advance_to(6.0)

    assert order == ["urgent", "event", "heartbeat"]


def test_clock_step_processes_one_event():
    clock = SimulationClock()
    processed = []

    clock.schedule(1.0, priority=1, callback=lambda t: processed.append(1.0))
    clock.schedule(2.0, priority=1, callback=lambda t: processed.append(2.0))
    clock.step()

    assert processed == [1.0]
    assert clock.now == 1.0


def test_clock_peek_returns_next_time():
    clock = SimulationClock()
    clock.schedule(7.5, priority=1, callback=lambda t: None)
    assert clock.peek() == 7.5


def test_clock_peek_empty_returns_inf():
    clock = SimulationClock()
    assert clock.peek() == float("inf")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_clock.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement SimulationClock**

`aisim/engine/clock.py`:
```python
from __future__ import annotations

import heapq
from typing import Callable


class SimulationClock:
    """Event-driven simulation clock using a priority heap queue.

    Events are ordered by (time, priority, insertion_order) for deterministic
    processing. Lower priority number = higher priority.
    """

    def __init__(self, initial_time: float = 0.0) -> None:
        self._now: float = initial_time
        self._queue: list[tuple[float, int, int, Callable]] = []
        self._counter: int = 0  # tie-breaker for deterministic ordering

    @property
    def now(self) -> float:
        return self._now

    def schedule(self, time: float, priority: int, callback: Callable[[float], None]) -> None:
        heapq.heappush(self._queue, (time, priority, self._counter, callback))
        self._counter += 1

    def peek(self) -> float:
        if not self._queue:
            return float("inf")
        return self._queue[0][0]

    def step(self) -> bool:
        """Process the next event. Returns False if no events remain."""
        if not self._queue:
            return False
        time, _priority, _counter, callback = heapq.heappop(self._queue)
        self._now = time
        callback(time)
        return True

    def advance_to(self, until: float) -> None:
        """Process all events up to and including the given time."""
        while self._queue and self._queue[0][0] <= until:
            self.step()
        self._now = until
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_clock.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/clock.py tests/engine/test_clock.py
git commit -m "feat: SimulationClock with priority-ordered event scheduling"
```

---

### Task 7: Dependency Graph and Transfer Functions

**Files:**
- Create: `aisim/engine/graph.py`
- Create: `tests/engine/test_graph.py`

- [ ] **Step 1: Write failing tests for dependency graph**

`tests/engine/test_graph.py`:
```python
import math
from aisim.engine.graph import DependencyGraph, TRANSFER_FUNCTIONS


def test_add_dependency_and_get_affected():
    g = DependencyGraph()
    g.add_dependency(
        upstream=0,
        downstream=1,
        dep_type="trade_dependency",
        weight=0.15,
        component_read="Economy.trade_balance",
        component_write="Economy.gdp",
        transfer_function="linear_dampened",
    )
    affected = g.get_affected(0)
    assert len(affected) == 1
    assert affected[0]["downstream"] == 1
    assert affected[0]["weight"] == 0.15


def test_get_affected_no_outgoing():
    g = DependencyGraph()
    g.add_dependency(upstream=0, downstream=1, dep_type="trade",
                     weight=0.1, component_read="a", component_write="b",
                     transfer_function="proportional")
    assert g.get_affected(1) == []


def test_transfer_function_linear_dampened():
    fn = TRANSFER_FUNCTIONS["linear_dampened"]
    result = fn(delta=-100e9, weight=0.15, dt=1.0)
    expected = -100e9 * 0.15 * (1 - math.exp(-1.0))
    assert abs(result - expected) < 1.0


def test_transfer_function_proportional():
    fn = TRANSFER_FUNCTIONS["proportional"]
    result = fn(delta=-100e9, weight=0.15, dt=1.0)
    assert result == -100e9 * 0.15 * 1.0


def test_transfer_function_threshold_below():
    fn = TRANSFER_FUNCTIONS["threshold"]
    result = fn(delta=0.05, weight=0.5, dt=1.0)
    assert result == 0  # below 0.1 threshold


def test_transfer_function_threshold_above():
    fn = TRANSFER_FUNCTIONS["threshold"]
    result = fn(delta=0.2, weight=0.5, dt=1.0)
    assert result == 0.2 * 0.5


def test_multiple_affected_entities():
    g = DependencyGraph()
    g.add_dependency(upstream=0, downstream=1, dep_type="trade",
                     weight=0.15, component_read="a", component_write="b",
                     transfer_function="proportional")
    g.add_dependency(upstream=0, downstream=2, dep_type="trade",
                     weight=0.20, component_read="a", component_write="b",
                     transfer_function="proportional")
    affected = g.get_affected(0)
    assert len(affected) == 2
    downstream_ids = {a["downstream"] for a in affected}
    assert downstream_ids == {1, 2}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_graph.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement DependencyGraph and transfer functions**

`aisim/engine/graph.py`:
```python
from __future__ import annotations

import math
from typing import Any, Callable

import networkx as nx

TransferFunction = Callable[[float, float, float], float]

TRANSFER_FUNCTIONS: dict[str, TransferFunction] = {
    "linear_dampened": lambda delta, weight, dt: delta * weight * (1 - math.exp(-dt)),
    "threshold": lambda delta, weight, dt: delta * weight if abs(delta) > 0.1 else 0,
    "proportional": lambda delta, weight, dt: delta * weight * dt,
}


class DependencyGraph:
    """Directed weighted graph modeling structural dependencies between entities.

    Edge direction convention: upstream → downstream.
    Following outgoing edges from a changed entity finds all entities it affects.
    """

    def __init__(self) -> None:
        self._graph = nx.DiGraph()

    def add_dependency(
        self,
        upstream: int,
        downstream: int,
        dep_type: str,
        weight: float,
        component_read: str,
        component_write: str,
        transfer_function: str,
    ) -> None:
        self._graph.add_edge(
            upstream,
            downstream,
            dep_type=dep_type,
            weight=weight,
            component_read=component_read,
            component_write=component_write,
            transfer_function=transfer_function,
        )

    def get_affected(self, entity_id: int) -> list[dict[str, Any]]:
        """Get all entities downstream of the given entity, with edge metadata."""
        if entity_id not in self._graph:
            return []
        result = []
        for _, downstream, data in self._graph.out_edges(entity_id, data=True):
            result.append({"downstream": downstream, **data})
        return result

    def get_upstream(self, entity_id: int) -> list[dict[str, Any]]:
        """Get all entities upstream of the given entity, with edge metadata."""
        if entity_id not in self._graph:
            return []
        result = []
        for upstream, _, data in self._graph.in_edges(entity_id, data=True):
            result.append({"upstream": upstream, **data})
        return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_graph.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph.py tests/engine/test_graph.py
git commit -m "feat: DependencyGraph with transfer functions"
```

---

### Task 8: Domain Protocol and Economics Domain

**Files:**
- Create: `aisim/domains/base.py`
- Create: `aisim/domains/economics.py`
- Create: `tests/domains/test_economics.py`

- [ ] **Step 1: Write failing tests for Economics domain**

`tests/domains/test_economics.py`:
```python
import math
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph
from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain


def _make_world_with_two_nations():
    """Helper: USA (id=0) and Russia (id=1) with a trade relationship (id=2)."""
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
    )
    trade = ws.create_entity(
        TradeRelationship(parties=[usa, russia], volume=30e9,
                          tariff_rate=0.05, dependency_score=0.01),
    )
    return ws, usa, russia, trade


def test_economics_domain_properties():
    domain = EconomicsDomain()
    assert domain.name == "economics"
    assert domain.heartbeat_interval == 1.0
    assert Economy in domain.owns
    assert TradeRelationship in domain.owns


def test_handle_sanction_reduces_trade_volume():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()

    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy", "sectors": ["energy", "finance"]},
        caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0

    # Trade volume should be reduced
    tr = ws.get_component(trade, TradeRelationship)
    assert tr.volume < 30e9


def test_update_continuous_changes_gdp():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()

    graph = DependencyGraph()
    graph.add_dependency(
        upstream=russia, downstream=usa, dep_type="trade_dependency",
        weight=0.01, component_read="Economy.trade_balance",
        component_write="Economy.gdp", transfer_function="proportional",
    )

    initial_gdp = ws.get_component(usa, Economy).gdp
    changes = domain.update_continuous(ws, dt=1.0, graph=graph)

    # GDP should change (baseline growth)
    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != initial_gdp


def test_check_thresholds_no_crisis():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()
    events = domain.check_thresholds(ws)
    assert events == []  # GDP is healthy, no crisis
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/domains/test_economics.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement Domain protocol**

`aisim/domains/base.py`:
```python
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph import DependencyGraph


class Domain(Protocol):
    name: str
    owns: list[type]
    reads: list[type]
    heartbeat_interval: float

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]: ...

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]: ...

    def check_thresholds(self, world: WorldState) -> list[SimEvent]: ...
```

- [ ] **Step 4: Implement EconomicsDomain**

`aisim/domains/economics.py`:
```python
from __future__ import annotations

from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph, TRANSFER_FUNCTIONS


# Severity multipliers for sanction impact on trade volume
_SANCTION_SEVERITY = {
    "light": 0.8,    # 20% reduction
    "moderate": 0.5,  # 50% reduction
    "heavy": 0.2,     # 80% reduction
}

# Baseline annual GDP growth rate (converted to daily in update_continuous)
_BASE_GROWTH_RATE = 0.02  # 2% per year


class EconomicsDomain:
    name = "economics"
    owns = [Economy, TradeRelationship]
    reads: list[type] = []
    event_types = {"sanction_imposed", "trade_deal_signed", "resource_shock"}
    heartbeat_interval = 1.0  # daily

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world)
        return []

    def _handle_sanction(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        severity = event.payload.get("severity", "moderate")
        multiplier = _SANCTION_SEVERITY.get(severity, 0.5)
        source = event.source
        target = event.target

        for eid, (tr,) in world.get_entities_with(TradeRelationship):
            if source in tr.parties and target in tr.parties:
                old_volume = tr.volume
                tr.volume = old_volume * multiplier
                changes.append(StateChange(
                    tick=event.time,
                    entity_id=eid,
                    component="TradeRelationship",
                    field="volume",
                    old_value=old_volume,
                    new_value=tr.volume,
                    domain=self.name,
                    trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

                # Sanctions also reduce trade_balance for the target entity
                # proportional to the lost trade volume
                lost_volume = old_volume - tr.volume
                target_econ = world.get_component(target, Economy)
                if target_econ is not None:
                    old_balance = target_econ.trade_balance
                    target_econ.trade_balance -= lost_volume
                    changes.append(StateChange(
                        tick=event.time,
                        entity_id=target,
                        component="Economy",
                        field="trade_balance",
                        old_value=old_balance,
                        new_value=target_econ.trade_balance,
                        domain=self.name,
                        trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []
        daily_growth = _BASE_GROWTH_RATE / 365.0

        for eid, (econ,) in world.get_entities_with(Economy):
            old_gdp = econ.gdp

            # Baseline growth
            growth = daily_growth * econ.gdp * dt

            # Trade dependency effects from graph
            # Delta is normalized by upstream GDP so weights stay in a sensible range
            for dep in graph.get_upstream(eid):
                upstream_id = dep["upstream"]
                upstream_econ = world.get_component(upstream_id, Economy)
                if upstream_econ is None or upstream_econ.gdp == 0:
                    continue
                tf_name = dep["transfer_function"]
                tf = TRANSFER_FUNCTIONS.get(tf_name)
                if tf is None:
                    continue
                # Normalize: trade_balance as fraction of upstream GDP (-1 to +1 range)
                normalized_balance = upstream_econ.trade_balance / upstream_econ.gdp
                trade_effect = tf(normalized_balance, dep["weight"], dt)
                # Scale effect relative to THIS entity's GDP
                growth += trade_effect * econ.gdp

            econ.gdp = old_gdp + growth

            if econ.gdp != old_gdp:
                changes.append(StateChange(
                    tick=0.0,  # caller sets actual tick
                    entity_id=eid,
                    component="Economy",
                    field="gdp",
                    old_value=old_gdp,
                    new_value=econ.gdp,
                    domain=self.name,
                    trigger="ode:gdp_growth",
                    caused_by=[],
                ))

        return changes

    def check_thresholds(self, world: WorldState) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (econ,) in world.get_entities_with(Economy):
            # GDP collapse threshold: >20% drop from reasonable baseline triggers crisis
            if econ.gdp < 0 or econ.unemployment > 0.25:
                events.append(SimEvent(
                    time=0.0,  # caller sets actual time
                    priority=1,
                    event_type="economic_crisis",
                    source=eid,
                    target=None,
                    payload={"gdp": econ.gdp, "unemployment": econ.unemployment},
                    caused_by=[],
                ))
        return events
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/domains/test_economics.py -v`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add aisim/domains/ tests/domains/
git commit -m "feat: Domain protocol and EconomicsDomain with GDP ODE and sanction handling"
```

---

### Task 9: Tick Processor with Bounds Enforcement

**Files:**
- Create: `aisim/engine/propagation.py`
- Create: `tests/engine/test_propagation.py`

- [ ] **Step 1: Write failing tests for TickProcessor**

`tests/engine/test_propagation.py`:
```python
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, EventBus
from aisim.engine.graph import DependencyGraph
from aisim.engine.propagation import TickProcessor
from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain


def _make_test_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
    )
    ws.create_entity(
        TradeRelationship(parties=[usa, russia], volume=30e9,
                          tariff_rate=0.05, dependency_score=0.01),
    )
    graph = DependencyGraph()
    graph.add_dependency(
        upstream=russia, downstream=usa, dep_type="trade",
        weight=0.01, component_read="Economy.trade_balance",
        component_write="Economy.gdp", transfer_function="proportional",
    )
    graph.add_dependency(
        upstream=usa, downstream=russia, dep_type="trade",
        weight=0.05, component_read="Economy.trade_balance",
        component_write="Economy.gdp", transfer_function="proportional",
    )
    bus = EventBus()
    domain = EconomicsDomain()
    return ws, graph, bus, domain, usa, russia


def test_tick_processor_processes_event():
    ws, graph, bus, domain, usa, russia = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])

    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy"}, caused_by=[],
    )
    changes = proc.process_tick(event, current_time=30.0)
    assert len(changes) > 0
    # At least one change should be trade volume reduction
    trade_changes = [c for c in changes if c.component == "TradeRelationship"]
    assert len(trade_changes) > 0


def test_tick_processor_runs_continuous_phase():
    ws, graph, bus, domain, usa, russia = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])

    initial_gdp = ws.get_component(usa, Economy).gdp
    # Process a heartbeat (no event, just continuous update)
    changes = proc.process_heartbeat(domain, current_time=1.0, dt=1.0)

    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != initial_gdp


def test_bounds_enforcement_clamps_gdp():
    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=-1000, inflation=0.03, unemployment=0.04,
                trade_balance=0, debt_to_gdp=0.5),
    )
    proc = TickProcessor(
        world=ws, graph=DependencyGraph(), bus=EventBus(), domains=[],
    )
    anomalies = proc.enforce_bounds(eid, Economy, ECONOMY_BOUNDS)
    econ = ws.get_component(eid, Economy)
    assert econ.gdp == 0  # clamped to lower bound
    assert len(anomalies) > 0
    assert anomalies[0].field == "gdp"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/engine/test_propagation.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement TickProcessor**

`aisim/engine/propagation.py`:
```python
from __future__ import annotations

from dataclasses import fields
from typing import Any

from aisim.components.economy import ECONOMY_BOUNDS
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import EventBus, SimEvent, StateChange
from aisim.engine.graph import DependencyGraph
from aisim.domains.base import Domain

# Map component types to their bounds dicts
_BOUNDS_REGISTRY: dict[type, dict[str, tuple[float, float]]] = {}


def register_bounds(component_type: type, bounds: dict[str, tuple[float, float]]) -> None:
    _BOUNDS_REGISTRY[component_type] = bounds


# Register known bounds
from aisim.components.economy import Economy
register_bounds(Economy, ECONOMY_BOUNDS)


class TickProcessor:
    """Orchestrates the 3-phase tick: discrete → continuous → resolution."""

    def __init__(
        self,
        world: WorldState,
        graph: DependencyGraph,
        bus: EventBus,
        domains: list[Domain],
    ) -> None:
        self.world = world
        self.graph = graph
        self.bus = bus
        self.domains = domains
        self._last_solved: dict[int, float] = {}  # entity_id → last_solved_at
        self._last_domain_solve: dict[str, float] = {}  # domain_name → last_solved_at

    def process_tick(self, event: SimEvent, current_time: float) -> list[StateChange]:
        """Process a discrete event through all 3 phases."""
        all_changes: list[StateChange] = []

        # Phase 1: DISCRETE — publish event, collect state changes
        for domain in self.domains:
            if event.event_type in self._get_subscriptions(domain):
                changes = domain.handle_event(event, self.world)
                for c in changes:
                    c.tick = current_time
                all_changes.extend(changes)

        # Phase 2: CONTINUOUS — re-solve affected entities
        affected_entities = set()
        for change in all_changes:
            for dep in self.graph.get_affected(change.entity_id):
                affected_entities.add(dep["downstream"])

        for domain in self.domains:
            dt = self._get_dt(current_time, affected_entities)
            continuous_changes = domain.update_continuous(
                self.world, dt=dt, graph=self.graph,
            )
            for c in continuous_changes:
                c.tick = current_time
            all_changes.extend(continuous_changes)

        # Phase 3: RESOLUTION — enforce bounds, check thresholds
        all_changes.extend(self._enforce_all_bounds(current_time))

        for domain in self.domains:
            new_events = domain.check_thresholds(self.world)
            for evt in new_events:
                evt.time = current_time + 1.0  # schedule for NEXT tick
                self.bus.publish(evt)

        for domain in self.domains:
            self._update_last_solved(current_time, domain_name=domain.name)
        return all_changes

    def process_heartbeat(self, domain: Domain, current_time: float, dt: float) -> list[StateChange]:
        """Process a domain heartbeat (continuous update only, no event)."""
        changes = domain.update_continuous(self.world, dt=dt, graph=self.graph)
        for c in changes:
            c.tick = current_time
        changes.extend(self._enforce_all_bounds(current_time))

        new_events = domain.check_thresholds(self.world)
        for evt in new_events:
            evt.time = current_time + domain.heartbeat_interval
            self.bus.publish(evt)

        self._update_last_solved(current_time, domain_name=domain.name)
        return changes

    def enforce_bounds(
        self, entity_id: int, component_type: type, bounds: dict[str, tuple[float, float]],
    ) -> list[StateChange]:
        """Clamp component fields to bounds. Returns anomalies for any clamped values."""
        component = self.world.get_component(entity_id, component_type)
        if component is None:
            return []
        anomalies: list[StateChange] = []
        for field_name, (lo, hi) in bounds.items():
            value = getattr(component, field_name, None)
            if value is None or not isinstance(value, (int, float)):
                continue
            if value < lo:
                setattr(component, field_name, lo)
                anomalies.append(StateChange(
                    tick=0.0, entity_id=entity_id,
                    component=component_type.__name__, field=field_name,
                    old_value=value, new_value=lo,
                    domain="engine", trigger="bounds:clamped",
                ))
            elif value > hi:
                setattr(component, field_name, hi)
                anomalies.append(StateChange(
                    tick=0.0, entity_id=entity_id,
                    component=component_type.__name__, field=field_name,
                    old_value=value, new_value=hi,
                    domain="engine", trigger="bounds:clamped",
                ))
        return anomalies

    def _enforce_all_bounds(self, current_time: float) -> list[StateChange]:
        anomalies: list[StateChange] = []
        for component_type, bounds in _BOUNDS_REGISTRY.items():
            for eid, (_comp,) in self.world.get_entities_with(component_type):
                for a in self.enforce_bounds(eid, component_type, bounds):
                    a.tick = current_time
                    anomalies.append(a)
        return anomalies

    def last_solved_at(self, domain_name: str) -> float | None:
        """Return the last time this domain's continuous phase was solved."""
        return self._last_domain_solve.get(domain_name)

    def _get_subscriptions(self, domain: Domain) -> set[str]:
        """Get event types a domain handles."""
        return getattr(domain, "event_types", set())

    def _get_dt(self, current_time: float, entity_ids: set[int]) -> float:
        """Calculate dt for continuous phase based on last solve times."""
        if not entity_ids or not self._last_solved:
            return 1.0
        oldest = min(self._last_solved.get(eid, 0.0) for eid in entity_ids)
        return max(current_time - oldest, 0.1)

    def _update_last_solved(self, current_time: float, domain_name: str | None = None) -> None:
        for eid, _ in self.world.get_entities_with(Economy):
            self._last_solved[eid] = current_time
        if domain_name:
            self._last_domain_solve[domain_name] = current_time
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/engine/test_propagation.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/propagation.py tests/engine/test_propagation.py
git commit -m "feat: TickProcessor with 3-phase processing and bounds enforcement"
```

---

### Task 10: World — Wiring Everything Together

**Files:**
- Create: `aisim/world.py`
- Create: `tests/test_integration.py`

- [ ] **Step 1: Write failing integration test**

`tests/test_integration.py`:
```python
from aisim.world import World


def test_world_creates_two_nations():
    world = World()
    assert world.registry.id_of("usa") >= 0
    assert world.registry.id_of("russia") >= 0


def test_world_run_produces_state_changes(capsys):
    world = World()
    world.run(ticks=60)
    captured = capsys.readouterr()
    # Should have printed state changes to terminal
    assert "usa" in captured.out.lower() or "russia" in captured.out.lower()


def test_sanction_impacts_trade_balance():
    world = World()
    russia_id = world.registry.id_of("russia")
    from aisim.components.economy import Economy
    initial_balance = world.state.get_component(russia_id, Economy).trade_balance

    world.run(ticks=60)  # sanction fires at tick 30

    final_balance = world.state.get_component(russia_id, Economy).trade_balance
    # Heavy sanctions should reduce Russia's trade balance
    assert final_balance < initial_balance


def test_sanction_affects_gdp_trajectory():
    """Sanctioned GDP should be lower than unsanctioned GDP."""
    from aisim.components.economy import Economy

    # Run with sanctions (default)
    world_sanctioned = World()
    world_sanctioned.run(ticks=60)
    russia_id = world_sanctioned.registry.id_of("russia")
    sanctioned_gdp = world_sanctioned.state.get_component(russia_id, Economy).gdp

    # Baseline growth only: initial GDP * (1 + daily_rate)^60
    initial_gdp = 1.9e12
    daily_rate = 0.02 / 365.0
    baseline_gdp = initial_gdp * (1 + daily_rate) ** 60

    # Sanctioned GDP should be lower than pure baseline growth
    assert sanctioned_gdp < baseline_gdp


def test_world_deterministic():
    """Same setup should produce identical results."""
    world1 = World()
    world1.run(ticks=60)

    world2 = World()
    world2.run(ticks=60)

    from aisim.components.economy import Economy
    usa1 = world1.state.get_component(world1.registry.id_of("usa"), Economy)
    usa2 = world2.state.get_component(world2.registry.id_of("usa"), Economy)
    assert usa1.gdp == usa2.gdp

    russia1 = world1.state.get_component(world1.registry.id_of("russia"), Economy)
    russia2 = world2.state.get_component(world2.registry.id_of("russia"), Economy)
    assert russia1.gdp == russia2.gdp
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_integration.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement World**

`aisim/world.py`:
```python
from __future__ import annotations

from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain
from aisim.engine.clock import SimulationClock
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import EventBus, SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.engine.propagation import TickProcessor


class World:
    """Top-level simulation setup and run loop for V0.1.

    Hardcodes 2 nations (USA, Russia) with a trade dependency.
    Injects a heavy sanction at day 30.
    """

    def __init__(self) -> None:
        self.registry = EntityRegistry()
        self.state = WorldState()
        self.clock = SimulationClock()
        self.bus = EventBus()
        self.graph = DependencyGraph()
        self.economics = EconomicsDomain()
        self.domains = [self.economics]

        self._setup_entities()
        self._setup_dependencies()
        self._setup_events()

        self.processor = TickProcessor(
            world=self.state,
            graph=self.graph,
            bus=self.bus,
            domains=self.domains,
        )

    def _setup_entities(self) -> None:
        usa_id = self.registry.register("usa")
        self.state.create_entity(
            Economy(
                gdp=25e12,
                inflation=0.03,
                unemployment=0.04,
                trade_balance=-500e9,
                debt_to_gdp=1.2,
            ),
            entity_id=usa_id,
        )

        russia_id = self.registry.register("russia")
        self.state.create_entity(
            Economy(
                gdp=1.9e12,
                inflation=0.06,
                unemployment=0.05,
                trade_balance=100e9,
                debt_to_gdp=0.2,
            ),
            entity_id=russia_id,
        )

        trade_id = self.registry.register("usa_russia_trade")
        self.state.create_entity(
            TradeRelationship(
                parties=[usa_id, russia_id],
                volume=30e9,
                tariff_rate=0.05,
                dependency_score=0.01,
            ),
            entity_id=trade_id,
        )

    def _setup_dependencies(self) -> None:
        usa = self.registry.id_of("usa")
        russia = self.registry.id_of("russia")

        # Russia's trade balance affects USA's GDP (small weight — minor partner)
        self.graph.add_dependency(
            upstream=russia, downstream=usa,
            dep_type="trade_dependency", weight=0.002,
            component_read="Economy.trade_balance",
            component_write="Economy.gdp",
            transfer_function="proportional",
        )
        # USA's trade balance affects Russia's GDP (larger weight — major partner)
        self.graph.add_dependency(
            upstream=usa, downstream=russia,
            dep_type="trade_dependency", weight=0.05,
            component_read="Economy.trade_balance",
            component_write="Economy.gdp",
            transfer_function="proportional",
        )

    def _setup_events(self) -> None:
        usa = self.registry.id_of("usa")
        russia = self.registry.id_of("russia")

        # Inject sanction at day 30
        sanction = SimEvent(
            time=30.0,
            priority=1,
            event_type="sanction_imposed",
            source=usa,
            target=russia,
            payload={"severity": "heavy", "sectors": ["energy", "finance"]},
            caused_by=[],
        )

        self.clock.schedule(
            sanction.time,
            priority=sanction.priority,
            callback=lambda t: self._handle_scheduled_event(sanction),
        )

        # Schedule economics heartbeats
        for day in range(1, 366):
            self.clock.schedule(
                float(day),
                priority=2,  # heartbeat = low priority
                callback=lambda t, d=day: self._handle_heartbeat(self.economics, t, dt=1.0),
            )

    def _handle_scheduled_event(self, event: SimEvent) -> None:
        changes = self.processor.process_tick(event, current_time=event.time)
        self._print_changes(event.time, changes, event=event)

    def _handle_heartbeat(self, domain, current_time: float, dt: float) -> None:
        # Skip if this domain already processed at this time (e.g., via an event tick)
        last = self.processor.last_solved_at(domain.name)
        if last is not None and last >= current_time:
            return
        changes = self.processor.process_heartbeat(domain, current_time, dt)
        if changes:
            self._print_changes(current_time, changes)

    def _print_changes(self, time: float, changes, event: SimEvent | None = None) -> None:
        if event:
            source_name = self.registry.name_of(event.source)
            target_name = self.registry.name_of(event.target) if event.target is not None else "global"
            print(f"\n[Day {time:.0f}] EVENT: {event.event_type} | {source_name} → {target_name}")
            print(f"  Payload: {event.payload}")

        for c in changes:
            entity_name = self.registry.name_of(c.entity_id)
            if isinstance(c.old_value, float) and isinstance(c.new_value, float):
                delta = c.new_value - c.old_value
                direction = "+" if delta > 0 else ""
                if abs(c.old_value) > 1e6:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.2e} → {c.new_value:.2e} ({direction}{delta:.2e}) "
                          f"[{c.trigger}]")
                else:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.4f} → {c.new_value:.4f} ({direction}{delta:.4f}) "
                          f"[{c.trigger}]")
            else:
                print(f"  {entity_name}.{c.component}.{c.field}: "
                      f"{c.old_value} → {c.new_value} [{c.trigger}]")

    def run(self, ticks: int = 365) -> None:
        """Run the simulation for the given number of ticks (days)."""
        self.clock.advance_to(float(ticks))
```

- [ ] **Step 4: Run integration tests**

Run: `pytest tests/test_integration.py -v`
Expected: 4 passed

- [ ] **Step 5: Run the full test suite**

Run: `pytest -v`
Expected: All tests pass (25 total across all test files)

- [ ] **Step 6: Commit**

```bash
git add aisim/world.py tests/test_integration.py
git commit -m "feat: World with 2-nation setup, sanction injection, and run loop"
```

---

### Task 11: CLI Entry Point

**Files:**
- Create: `aisim/__main__.py`

- [ ] **Step 1: Create the entry point**

`aisim/__main__.py`:
```python
"""Run AISim V0.1: 2-nation sanctions cascade simulation."""

from aisim.world import World


def main() -> None:
    print("=" * 60)
    print("AISim V0.1 — World Scenario Explorer")
    print("Scenario: USA sanctions Russia (heavy, day 30)")
    print("Entities: USA, Russia")
    print("Domain: Economics (daily heartbeat)")
    print("Duration: 60 days")
    print("=" * 60)

    world = World()
    world.run(ticks=60)

    # Print final state summary
    from aisim.components.economy import Economy

    print("\n" + "=" * 60)
    print("FINAL STATE (Day 60)")
    print("=" * 60)
    for name in ["usa", "russia"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        print(f"\n{name.upper()}:")
        print(f"  GDP:           ${econ.gdp:.2e}")
        print(f"  Inflation:     {econ.inflation:.2%}")
        print(f"  Unemployment:  {econ.unemployment:.2%}")
        print(f"  Trade Balance: ${econ.trade_balance:.2e}")
        print(f"  Debt/GDP:      {econ.debt_to_gdp:.2f}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Test the CLI**

Run: `python -m aisim`
Expected: Simulation output showing state changes day by day, with a clear sanction event at day 30, and a final state summary. No errors.

- [ ] **Step 3: Commit**

```bash
git add aisim/__main__.py
git commit -m "feat: CLI entry point for V0.1 sanctions simulation"
```

---

### Task 12: Final Verification and Cleanup

**Files:**
- Modify: `aisim/components/__init__.py` — add re-exports
- Modify: `aisim/engine/__init__.py` — add re-exports

- [ ] **Step 1: Add re-exports for clean imports**

`aisim/components/__init__.py`:
```python
from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.components.relationships import TradeRelationship

__all__ = ["Economy", "ECONOMY_BOUNDS", "TradeRelationship"]
```

`aisim/engine/__init__.py`:
```python
from aisim.engine.clock import SimulationClock
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import EventBus, SimEvent, StateChange
from aisim.engine.graph import DependencyGraph, TRANSFER_FUNCTIONS
from aisim.engine.propagation import TickProcessor

__all__ = [
    "SimulationClock",
    "EntityRegistry",
    "WorldState",
    "EventBus",
    "SimEvent",
    "StateChange",
    "DependencyGraph",
    "TRANSFER_FUNCTIONS",
    "TickProcessor",
]
```

- [ ] **Step 2: Run full test suite**

Run: `pytest -v --tb=short`
Expected: All tests pass

- [ ] **Step 3: Run the simulation end-to-end**

Run: `python -m aisim`
Expected: Clean output showing daily economic updates and the sanctions cascade

- [ ] **Step 4: Commit**

```bash
git add aisim/components/__init__.py aisim/engine/__init__.py
git commit -m "chore: add re-exports for clean public API"
```

- [ ] **Step 5: Tag the release**

```bash
git tag v0.1.0
```
