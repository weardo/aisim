# AISim V0.2 — Geopolitics Domain, 5 Nations, YAML Scenarios

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expand from 2 to 5 nations, add Diplomacy + BehaviorProfile components, add a Geopolitics domain with tension/alliance/decision models, load scenarios from YAML files, and output results to CSV.

**Architecture:** Builds on V0.1's engine (clock, ECS, event bus, dependency graph, tick processor). Adds new components, a second domain, a YAML scenario loader, and CSV export. The World class becomes data-driven (loaded from YAML) instead of hardcoded.

**Tech Stack:** Existing V0.1 stack + PyYAML for scenario loading, csv stdlib for output

**Spec:** `docs/superpowers/specs/2026-03-29-aisim-world-simulator-design.md`

---

## File Structure

New/modified files only:

```
aisim/
├── aisim/
│   ├── components/
│   │   ├── diplomacy.py          # NEW: Diplomacy dataclass
│   │   ├── behavior.py           # NEW: BehaviorProfile dataclass
│   │   └── relationships.py      # MODIFY: add Alliance dataclass
│   ├── domains/
│   │   └── geopolitics.py        # NEW: GeopoliticsDomain
│   ├── engine/
│   │   └── propagation.py        # MODIFY: register new bounds
│   ├── scenario.py               # NEW: YAML scenario loader
│   ├── output.py                 # NEW: CSV export
│   └── world.py                  # MODIFY: data-driven from scenario
├── data/
│   └── world_2026/
│       ├── nations.csv           # NEW: 5 nations with economic data
│       ├── trade.csv             # NEW: trade relationships
│       ├── alliances.csv         # NEW: alliance data
│       └── profiles.csv          # NEW: behavior profiles
├── scenarios/
│   └── sanctions_cascade.yaml    # NEW: the sanctions scenario as YAML
└── tests/
    ├── domains/
    │   └── test_geopolitics.py   # NEW
    ├── test_scenario.py          # NEW
    ├── test_output.py            # NEW
    └── test_integration.py       # MODIFY: expand for 5 nations
```

---

### Task 1: Diplomacy and BehaviorProfile Components

**Files:**
- Create: `aisim/components/diplomacy.py`
- Create: `aisim/components/behavior.py`
- Modify: `aisim/components/relationships.py` — add Alliance
- Modify: `aisim/components/__init__.py` — re-export new types
- Create: `tests/engine/test_components.py`

- [ ] **Step 1: Write failing tests**

`tests/engine/test_components.py`:
```python
from aisim.components.diplomacy import Diplomacy, DIPLOMACY_BOUNDS
from aisim.components.behavior import BehaviorProfile, BEHAVIOR_BOUNDS
from aisim.components.relationships import Alliance


def test_diplomacy_creation():
    d = Diplomacy(
        alliances=[], rivals=[1], sanctions_imposed=[],
        sanctions_received=[], diplomatic_tension={1: 0.7},
    )
    assert d.diplomatic_tension[1] == 0.7


def test_diplomacy_bounds():
    assert "diplomatic_tension" not in DIPLOMACY_BOUNDS  # dict field, not bounded directly


def test_behavior_profile_creation():
    bp = BehaviorProfile(
        aggression=0.65, risk_tolerance=0.4,
        cooperation_bias=0.3, economic_priority=0.6,
    )
    assert bp.aggression == 0.65
    assert bp.economic_priority == 0.6


def test_behavior_bounds():
    assert BEHAVIOR_BOUNDS["aggression"] == (0.0, 1.0)
    assert BEHAVIOR_BOUNDS["risk_tolerance"] == (0.0, 1.0)


def test_alliance_creation():
    a = Alliance(
        members=[0, 1], alliance_type="military",
        strength=0.8, binding=True,
    )
    assert a.strength == 0.8
    assert a.binding is True
```

- [ ] **Step 2: Implement components**

`aisim/components/diplomacy.py`:
```python
from dataclasses import dataclass, field


@dataclass
class Diplomacy:
    alliances: list[int] = field(default_factory=list)
    rivals: list[int] = field(default_factory=list)
    sanctions_imposed: list[int] = field(default_factory=list)
    sanctions_received: list[int] = field(default_factory=list)
    diplomatic_tension: dict[int, float] = field(default_factory=dict)


DIPLOMACY_BOUNDS: dict[str, tuple[float, float]] = {}
```

`aisim/components/behavior.py`:
```python
from dataclasses import dataclass


@dataclass
class BehaviorProfile:
    aggression: float
    risk_tolerance: float
    cooperation_bias: float
    economic_priority: float


BEHAVIOR_BOUNDS: dict[str, tuple[float, float]] = {
    "aggression": (0.0, 1.0),
    "risk_tolerance": (0.0, 1.0),
    "cooperation_bias": (0.0, 1.0),
    "economic_priority": (0.0, 1.0),
}
```

Add to `aisim/components/relationships.py`:
```python
@dataclass
class Alliance:
    members: list[int]
    alliance_type: str
    strength: float
    binding: bool
```

Register new bounds in `aisim/engine/propagation.py` (add after existing register_bounds call):
```python
from aisim.components.behavior import BehaviorProfile, BEHAVIOR_BOUNDS
register_bounds(BehaviorProfile, BEHAVIOR_BOUNDS)
```

Update `aisim/components/__init__.py` to re-export all new types.

- [ ] **Step 3: Run tests, verify pass, commit**

Run: `.venv/bin/pytest tests/engine/test_components.py -v`
Commit: `git commit -m "feat: Diplomacy, BehaviorProfile, and Alliance components"`

---

### Task 2: Static Data Files (5 Nations)

**Files:**
- Create: `data/world_2026/nations.csv`
- Create: `data/world_2026/trade.csv`
- Create: `data/world_2026/alliances.csv`
- Create: `data/world_2026/profiles.csv`

- [ ] **Step 1: Create nations.csv**

```csv
name,gdp,inflation,unemployment,trade_balance,debt_to_gdp
usa,25000000000000,0.03,0.04,-500000000000,1.2
china,18000000000000,0.02,0.05,300000000000,0.8
russia,1900000000000,0.06,0.05,100000000000,0.2
eu,17000000000000,0.025,0.065,-100000000000,0.9
india,3500000000000,0.05,0.08,-50000000000,0.85
```

- [ ] **Step 2: Create trade.csv**

```csv
party_a,party_b,volume,tariff_rate,dependency_score
usa,china,700000000000,0.15,0.3
usa,eu,800000000000,0.03,0.25
usa,russia,30000000000,0.05,0.01
china,eu,600000000000,0.05,0.15
china,india,120000000000,0.08,0.1
russia,eu,250000000000,0.04,0.2
russia,india,40000000000,0.06,0.05
```

- [ ] **Step 3: Create alliances.csv**

```csv
members,type,strength,binding
usa;eu,military,0.9,true
usa;eu,economic,0.85,true
china;russia,political,0.6,false
```

- [ ] **Step 4: Create profiles.csv**

```csv
name,aggression,risk_tolerance,cooperation_bias,economic_priority
usa,0.5,0.6,0.6,0.5
china,0.4,0.5,0.5,0.7
russia,0.65,0.5,0.3,0.4
eu,0.2,0.3,0.85,0.7
india,0.3,0.4,0.6,0.65
```

- [ ] **Step 5: Commit**

Commit: `git commit -m "feat: static data files for 5 nations (World Bank/SIPRI baseline)"`

---

### Task 3: YAML Scenario Loader

**Files:**
- Create: `aisim/scenario.py`
- Create: `scenarios/sanctions_cascade.yaml`
- Create: `tests/test_scenario.py`

- [ ] **Step 1: Write failing tests**

`tests/test_scenario.py`:
```python
import tempfile, os, yaml
from aisim.scenario import Scenario


def _make_temp_scenario(content: dict) -> str:
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
    yaml.dump(content, f)
    f.close()
    return f.name


def test_scenario_load_basic():
    path = _make_temp_scenario({
        "name": "test",
        "start_date": "2026-01-01",
        "duration_ticks": 100,
        "base_data": "data/world_2026",
    })
    try:
        s = Scenario.load(path)
        assert s.name == "test"
        assert s.duration_ticks == 100
        assert s.base_data == "data/world_2026"
    finally:
        os.unlink(path)


def test_scenario_with_events():
    path = _make_temp_scenario({
        "name": "test",
        "start_date": "2026-01-01",
        "duration_ticks": 365,
        "base_data": "data/world_2026",
        "events": [
            {"tick": 30, "type": "sanction_imposed", "source": "usa",
             "target": "russia", "payload": {"severity": "heavy"}},
        ],
    })
    try:
        s = Scenario.load(path)
        assert len(s.events) == 1
        assert s.events[0]["type"] == "sanction_imposed"
    finally:
        os.unlink(path)


def test_scenario_with_overrides():
    path = _make_temp_scenario({
        "name": "test",
        "start_date": "2026-01-01",
        "duration_ticks": 100,
        "base_data": "data/world_2026",
        "overrides": {"russia": {"economy.gdp": 1.5e12}},
    })
    try:
        s = Scenario.load(path)
        assert s.overrides["russia"]["economy.gdp"] == 1.5e12
    finally:
        os.unlink(path)


def test_scenario_with_outputs():
    path = _make_temp_scenario({
        "name": "test",
        "start_date": "2026-01-01",
        "duration_ticks": 100,
        "base_data": "data/world_2026",
        "outputs": [
            {"entity": "russia", "fields": ["economy.gdp", "economy.inflation"]},
        ],
    })
    try:
        s = Scenario.load(path)
        assert len(s.outputs) == 1
        assert s.outputs[0]["entity"] == "russia"
    finally:
        os.unlink(path)
```

- [ ] **Step 2: Implement Scenario**

`aisim/scenario.py`:
```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass
class Scenario:
    name: str
    start_date: str
    duration_ticks: int
    base_data: str
    events: list[dict[str, Any]] = field(default_factory=list)
    overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    outputs: list[dict[str, Any]] = field(default_factory=list)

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
        )
```

- [ ] **Step 3: Create the sanctions cascade scenario YAML**

`scenarios/sanctions_cascade.yaml`:
```yaml
name: "Russia Sanctions Cascade"
start_date: "2026-01-01"
duration_ticks: 365
base_data: "data/world_2026"

overrides:
  russia:
    behavior.aggression: 0.7

events:
  - tick: 30
    type: "sanction_imposed"
    source: "usa"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["energy", "finance", "technology"]

  - tick: 45
    type: "sanction_imposed"
    source: "eu"
    target: "russia"
    payload:
      severity: "moderate"
      sectors: ["energy"]

outputs:
  - entity: "russia"
    fields: ["economy.gdp", "economy.trade_balance"]
  - entity: "usa"
    fields: ["economy.gdp"]
  - entity: "eu"
    fields: ["economy.gdp", "economy.inflation"]
  - entity: "china"
    fields: ["economy.gdp", "economy.trade_balance"]
  - entity: "india"
    fields: ["economy.gdp"]
```

- [ ] **Step 4: Add PyYAML dependency**

Add `"pyyaml>=6.0"` to `dependencies` in `pyproject.toml`, then `pip install -e ".[dev]"`.

- [ ] **Step 5: Run tests, commit**

Run: `.venv/bin/pytest tests/test_scenario.py -v`
Commit: `git commit -m "feat: YAML scenario loader with events, overrides, and outputs"`

---

### Task 4: Data Loader (CSV → World)

**Files:**
- Create: `aisim/data/loader.py`
- Create: `tests/test_data_loader.py`

- [ ] **Step 1: Write failing tests**

`tests/test_data_loader.py`:
```python
from aisim.data.loader import load_nations, load_trade, load_alliances, load_profiles
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.components.relationships import TradeRelationship


def test_load_nations():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    assert reg.id_of("usa") >= 0
    assert reg.id_of("china") >= 0
    assert reg.id_of("russia") >= 0
    assert reg.id_of("eu") >= 0
    assert reg.id_of("india") >= 0
    econ = ws.get_component(reg.id_of("usa"), Economy)
    assert econ.gdp == 25e12


def test_load_trade():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    trade_entities = load_trade("data/world_2026/trade.csv", reg, ws)
    assert len(trade_entities) == 7  # 7 trade relationships
    # Check one trade relationship exists
    for eid in trade_entities:
        tr = ws.get_component(eid, TradeRelationship)
        assert tr is not None
        assert len(tr.parties) == 2


def test_load_profiles():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    load_profiles("data/world_2026/profiles.csv", reg, ws)
    bp = ws.get_component(reg.id_of("russia"), BehaviorProfile)
    assert bp.aggression == 0.65


def test_load_alliances():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    alliance_entities = load_alliances("data/world_2026/alliances.csv", reg, ws)
    assert len(alliance_entities) >= 2  # at least usa-eu military + economic
```

- [ ] **Step 2: Implement data loader**

`aisim/data/loader.py`:
```python
from __future__ import annotations

import csv

from aisim.components.behavior import BehaviorProfile
from aisim.components.diplomacy import Diplomacy
from aisim.components.economy import Economy
from aisim.components.relationships import Alliance, TradeRelationship
from aisim.engine.ecs import EntityRegistry, WorldState


def load_nations(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    """Load nations from CSV. Creates entity with Economy + Diplomacy components."""
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.register(row["name"])
            world.create_entity(
                Economy(
                    gdp=float(row["gdp"]),
                    inflation=float(row["inflation"]),
                    unemployment=float(row["unemployment"]),
                    trade_balance=float(row["trade_balance"]),
                    debt_to_gdp=float(row["debt_to_gdp"]),
                ),
                Diplomacy(),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


def load_trade(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    """Load trade relationships from CSV."""
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            a_id = registry.id_of(row["party_a"])
            b_id = registry.id_of(row["party_b"])
            name = f"{row['party_a']}_{row['party_b']}_trade"
            eid = registry.register(name)
            world.create_entity(
                TradeRelationship(
                    parties=[a_id, b_id],
                    volume=float(row["volume"]),
                    tariff_rate=float(row["tariff_rate"]),
                    dependency_score=float(row["dependency_score"]),
                ),
                entity_id=eid,
            )
            entity_ids.append(eid)
    return entity_ids


def load_alliances(path: str, registry: EntityRegistry, world: WorldState) -> list[int]:
    """Load alliances from CSV."""
    entity_ids = []
    with open(path) as f:
        for row in csv.DictReader(f):
            member_names = row["members"].split(";")
            member_ids = [registry.id_of(n) for n in member_names]
            name = f"{'_'.join(member_names)}_{row['type']}_alliance"
            eid = registry.register(name)
            world.create_entity(
                Alliance(
                    members=member_ids,
                    alliance_type=row["type"],
                    strength=float(row["strength"]),
                    binding=row["binding"].lower() == "true",
                ),
                entity_id=eid,
            )
            # Update Diplomacy components for members
            for mid in member_ids:
                diplo = world.get_component(mid, Diplomacy)
                if diplo is not None:
                    for other in member_ids:
                        if other != mid and eid not in diplo.alliances:
                            diplo.alliances.append(eid)
            entity_ids.append(eid)
    return entity_ids


def load_profiles(path: str, registry: EntityRegistry, world: WorldState) -> None:
    """Load behavior profiles from CSV and attach to entities."""
    with open(path) as f:
        for row in csv.DictReader(f):
            eid = registry.id_of(row["name"])
            world.add_component(eid, BehaviorProfile(
                aggression=float(row["aggression"]),
                risk_tolerance=float(row["risk_tolerance"]),
                cooperation_bias=float(row["cooperation_bias"]),
                economic_priority=float(row["economic_priority"]),
            ))
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/test_data_loader.py -v`
Commit: `git commit -m "feat: CSV data loader for nations, trade, alliances, profiles"`

---

### Task 5: Geopolitics Domain

**Files:**
- Create: `aisim/domains/geopolitics.py`
- Create: `tests/domains/test_geopolitics.py`

- [ ] **Step 1: Write failing tests**

`tests/domains/test_geopolitics.py`:
```python
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.domains.geopolitics import GeopoliticsDomain


def _make_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
        Diplomacy(alliances=[], rivals=[],
                  sanctions_imposed=[], sanctions_received=[],
                  diplomatic_tension={}),
        BehaviorProfile(aggression=0.5, risk_tolerance=0.6,
                        cooperation_bias=0.6, economic_priority=0.5),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
        Diplomacy(alliances=[], rivals=[],
                  sanctions_imposed=[], sanctions_received=[],
                  diplomatic_tension={usa: 0.5}),
        BehaviorProfile(aggression=0.65, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.4),
    )
    return ws, usa, russia


def test_geopolitics_properties():
    domain = GeopoliticsDomain()
    assert domain.name == "geopolitics"
    assert domain.heartbeat_interval == 7.0
    assert Diplomacy in domain.owns


def test_handle_sanction_updates_diplomacy():
    ws, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    # Tension should increase
    diplo = ws.get_component(russia, Diplomacy)
    assert diplo.diplomatic_tension.get(usa, 0) > 0.5
    # Russia should track sanction
    assert usa in diplo.sanctions_received


def test_update_continuous_decays_tension():
    ws, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    graph = DependencyGraph()
    # Set high tension
    diplo = ws.get_component(russia, Diplomacy)
    diplo.diplomatic_tension[usa] = 0.9
    domain.update_continuous(ws, dt=7.0, graph=graph)
    # Tension should decay slightly toward equilibrium
    new_tension = diplo.diplomatic_tension[usa]
    assert new_tension < 0.9  # decayed
```

- [ ] **Step 2: Implement GeopoliticsDomain**

`aisim/domains/geopolitics.py`:
```python
from __future__ import annotations

from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph

_TENSION_INCREASE = {
    "light": 0.05,
    "moderate": 0.15,
    "heavy": 0.3,
}

_TENSION_DECAY_RATE = 0.02  # per day


class GeopoliticsDomain:
    name = "geopolitics"
    owns = [Diplomacy]
    reads = [Economy, BehaviorProfile]
    event_types = {"sanction_imposed", "war_declared", "treaty_signed"}
    heartbeat_interval = 7.0  # weekly

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world)
        return []

    def _handle_sanction(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        source = event.source
        target = event.target
        severity = event.payload.get("severity", "moderate")
        tension_delta = _TENSION_INCREASE.get(severity, 0.15)

        target_diplo = world.get_component(target, Diplomacy)
        if target_diplo is not None:
            old_tension = target_diplo.diplomatic_tension.get(source, 0.0)
            new_tension = min(old_tension + tension_delta, 1.0)
            target_diplo.diplomatic_tension[source] = new_tension
            changes.append(StateChange(
                tick=event.time, entity_id=target,
                component="Diplomacy", field="diplomatic_tension",
                old_value=old_tension, new_value=new_tension,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            if source not in target_diplo.sanctions_received:
                target_diplo.sanctions_received.append(source)

        source_diplo = world.get_component(source, Diplomacy)
        if source_diplo is not None:
            if target not in source_diplo.sanctions_imposed:
                source_diplo.sanctions_imposed.append(target)

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (diplo,) in world.get_entities_with(Diplomacy):
            for other_id in list(diplo.diplomatic_tension.keys()):
                old_tension = diplo.diplomatic_tension[other_id]
                if old_tension <= 0:
                    continue
                # Decay tension toward 0 over time
                decay = _TENSION_DECAY_RATE * dt
                new_tension = max(old_tension - decay, 0.0)
                diplo.diplomatic_tension[other_id] = new_tension

                if new_tension != old_tension:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid,
                        component="Diplomacy", field="diplomatic_tension",
                        old_value=old_tension, new_value=new_tension,
                        domain=self.name, trigger="continuous:tension_decay",
                    ))

        return changes

    def check_thresholds(self, world: WorldState) -> list[SimEvent]:
        return []  # V0.2: no threshold-triggered events yet
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/domains/test_geopolitics.py -v`
Commit: `git commit -m "feat: GeopoliticsDomain with tension tracking and decay"`

---

### Task 6: CSV Output

**Files:**
- Create: `aisim/output.py`
- Create: `tests/test_output.py`

- [ ] **Step 1: Write failing tests**

`tests/test_output.py`:
```python
import csv, os, tempfile
from aisim.engine.event_bus import StateChange
from aisim.output import CSVRecorder


def test_csv_recorder_writes_header():
    path = tempfile.mktemp(suffix=".csv")
    try:
        rec = CSVRecorder(path)
        rec.close()
        with open(path) as f:
            reader = csv.reader(f)
            header = next(reader)
            assert "tick" in header
            assert "entity_id" in header
    finally:
        os.unlink(path)


def test_csv_recorder_records_changes():
    path = tempfile.mktemp(suffix=".csv")
    try:
        rec = CSVRecorder(path)
        rec.record(StateChange(
            tick=1.0, entity_id=0, component="Economy", field="gdp",
            old_value=25e12, new_value=25.1e12, domain="economics",
            trigger="ode:gdp_growth",
        ))
        rec.close()
        with open(path) as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            assert len(rows) == 1
            assert rows[0]["tick"] == "1.0"
            assert rows[0]["field"] == "gdp"
    finally:
        os.unlink(path)
```

- [ ] **Step 2: Implement CSVRecorder**

`aisim/output.py`:
```python
from __future__ import annotations

import csv
from typing import TextIO

from aisim.engine.event_bus import StateChange

_FIELDS = ["tick", "entity_id", "component", "field", "old_value", "new_value", "domain", "trigger"]


class CSVRecorder:
    """Records state changes to a CSV file."""

    def __init__(self, path: str) -> None:
        self._file: TextIO = open(path, "w", newline="")
        self._writer = csv.DictWriter(self._file, fieldnames=_FIELDS)
        self._writer.writeheader()

    def record(self, change: StateChange) -> None:
        self._writer.writerow({
            "tick": change.tick,
            "entity_id": change.entity_id,
            "component": change.component,
            "field": change.field,
            "old_value": change.old_value,
            "new_value": change.new_value,
            "domain": change.domain,
            "trigger": change.trigger,
        })

    def record_many(self, changes: list[StateChange]) -> None:
        for c in changes:
            self.record(c)

    def close(self) -> None:
        self._file.close()
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/test_output.py -v`
Commit: `git commit -m "feat: CSVRecorder for state change output"`

---

### Task 7: Data-Driven World + Integration

**Files:**
- Modify: `aisim/world.py` — load from scenario + CSV data
- Modify: `aisim/__main__.py` — accept scenario file arg
- Modify: `tests/test_integration.py` — test 5-nation scenario

- [ ] **Step 1: Rewrite World to be data-driven**

`aisim/world.py` — replace entirely with a version that:
- Takes a `Scenario` object
- Loads nations, trade, alliances, profiles from `base_data` CSVs
- Applies overrides from scenario
- Schedules events from scenario
- Registers both Economics and Geopolitics domains
- Builds dependency graph from trade data
- Accepts an optional CSVRecorder
- Has a `World.from_scenario(path)` classmethod for convenience

The key changes:
- `__init__` takes `scenario: Scenario` parameter
- `_setup_entities` replaced by `load_nations + load_trade + load_alliances + load_profiles`
- `_setup_dependencies` builds graph from trade relationships automatically
- `_setup_events` reads from `scenario.events`
- Heartbeats registered for both domains (economics daily, geopolitics weekly)
- `_handle_heartbeat` and `_handle_scheduled_event` pass changes to CSVRecorder if present

- [ ] **Step 2: Update `__main__.py`**

Accept optional CLI arg: `python -m aisim scenarios/sanctions_cascade.yaml`
If no arg, use default hardcoded scenario.

- [ ] **Step 3: Update integration tests**

```python
def test_five_nation_scenario():
    """Load the sanctions cascade scenario with 5 nations."""
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.run()
    from aisim.components.economy import Economy
    # All 5 nations should exist
    for name in ["usa", "china", "russia", "eu", "india"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None
        assert econ.gdp > 0


def test_csv_output_produced():
    """Running with output_path should create a CSV file."""
    import tempfile, os
    path = tempfile.mktemp(suffix=".csv")
    try:
        world = World.from_scenario("scenarios/sanctions_cascade.yaml", output_path=path)
        world.run()
        assert os.path.exists(path)
        with open(path) as f:
            lines = f.readlines()
            assert len(lines) > 100  # should have many state changes
    finally:
        if os.path.exists(path):
            os.unlink(path)
```

- [ ] **Step 4: Run full test suite, commit**

Run: `.venv/bin/pytest -v`
Commit: `git commit -m "feat: data-driven World from YAML scenarios with 5 nations and CSV output"`

- [ ] **Step 5: Tag release**

```bash
git tag v0.2.0
```
