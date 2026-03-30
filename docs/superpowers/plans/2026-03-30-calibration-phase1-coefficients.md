# Calibration Phase 1: Coefficient System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract all 22 hardcoded cross-domain coefficients into a central `Coefficients` dataclass, make them configurable via YAML, and wire them into all 11 domains — so the Bayesian optimizer (Phase 4) can tune them.

**Architecture:** A `Coefficients` dataclass with defaults matching current hardcoded values. Stored on `WorldState.coefficients`. Domains read `world.coefficients.X` instead of hardcoded constants. Serialized to/from YAML. Backward compatible — omitting coefficients uses current defaults.

**Tech Stack:** Existing stack + PyYAML (already installed)

**Spec:** `docs/superpowers/specs/2026-03-30-historical-replay-calibration-design.md` — Section 3

---

## File Structure

```
aisim/
├── aisim/
│   ├── calibration/
│   │   ├── __init__.py
│   │   └── coefficients.py      # NEW: Coefficients dataclass + YAML I/O
│   ├── engine/
│   │   └── ecs.py               # MODIFY: add coefficients attribute to WorldState
│   └── domains/
│       ├── economics.py          # MODIFY: replace 13 hardcoded values
│       ├── finance.py            # MODIFY: replace 2 hardcoded values
│       ├── social.py             # MODIFY: replace 4 hardcoded values
│       ├── military.py           # MODIFY: replace 1 hardcoded value
│       ├── geopolitics.py        # MODIFY: replace 1 hardcoded value
│       └── climate.py            # MODIFY: replace 1 hardcoded value
├── tests/
│   ├── calibration/
│   │   ├── __init__.py
│   │   └── test_coefficients.py  # NEW
│   └── test_cross_domain.py      # MODIFY: add coefficient propagation tests
```

---

### Task 1: Coefficients Dataclass + YAML I/O

**Files:**
- Create: `aisim/calibration/__init__.py`
- Create: `aisim/calibration/coefficients.py`
- Create: `tests/calibration/__init__.py`
- Create: `tests/calibration/test_coefficients.py`

- [ ] **Step 1: Write failing tests**

`tests/calibration/test_coefficients.py`:
```python
import os
import tempfile
from aisim.calibration.coefficients import Coefficients, save_coefficients, load_coefficients


def test_coefficients_defaults():
    c = Coefficients()
    assert c.military_gdp_drag == 0.002
    assert c.taylor_smoothing == 0.95
    assert c.tech_gdp_boost == 0.15
    assert c.population_gdp_boost == 0.5


def test_coefficients_custom():
    c = Coefficients(military_gdp_drag=0.005, taylor_smoothing=0.90)
    assert c.military_gdp_drag == 0.005
    assert c.taylor_smoothing == 0.90
    # Other fields keep defaults
    assert c.tech_gdp_boost == 0.15


def test_save_and_load_yaml():
    c = Coefficients(military_gdp_drag=0.003, war_gdp_drag=0.02)
    path = tempfile.mktemp(suffix=".yaml")
    try:
        save_coefficients(c, path)
        loaded = load_coefficients(path)
        assert loaded.military_gdp_drag == 0.003
        assert loaded.war_gdp_drag == 0.02
        assert loaded.tech_gdp_boost == 0.15  # default preserved
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_load_partial_yaml():
    """YAML with only some fields should fill rest with defaults."""
    path = tempfile.mktemp(suffix=".yaml")
    try:
        with open(path, "w") as f:
            f.write("military_gdp_drag: 0.004\n")
        loaded = load_coefficients(path)
        assert loaded.military_gdp_drag == 0.004
        assert loaded.taylor_smoothing == 0.95  # default
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_coefficients_to_dict():
    c = Coefficients()
    d = c.to_dict()
    assert isinstance(d, dict)
    assert d["military_gdp_drag"] == 0.002
    assert len(d) == 22


def test_coefficients_field_names():
    c = Coefficients()
    names = c.field_names()
    assert "military_gdp_drag" in names
    assert "taylor_smoothing" in names
    assert len(names) == 22
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/calibration/test_coefficients.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement Coefficients**

`aisim/calibration/__init__.py`:
```python
from aisim.calibration.coefficients import Coefficients, save_coefficients, load_coefficients

__all__ = ["Coefficients", "save_coefficients", "load_coefficients"]
```

`aisim/calibration/coefficients.py`:
```python
"""Central coefficient registry for cross-domain simulation parameters.

All values default to the currently hardcoded constants across domains.
These can be tuned by the Bayesian calibration optimizer.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, asdict
from typing import Any

import yaml


@dataclass
class Coefficients:
    # Economy <- Military
    military_gdp_drag: float = 0.002        # drag from excess military spending (>2% GDP)
    war_gdp_drag: float = 0.01              # drag per active conflict

    # Economy <- Energy
    energy_inflation_pass: float = 0.003     # inflation pass-through from energy price

    # Economy <- Social
    unrest_gdp_drag: float = 0.02            # drag from social unrest
    instability_gdp_drag: float = 0.03       # drag when stability < 0.5

    # Economy <- Technology
    tech_gdp_boost: float = 0.15             # R&D elasticity (Griliches)
    digital_infra_boost: float = 0.001       # broadband-growth link

    # Economy <- Finance
    interest_rate_gdp_drag: float = 0.004    # drag per 1pp real rate above neutral

    # Economy <- Climate
    climate_gdp_drag: float = 0.005          # drag from disaster risk (DICE)

    # Economy <- Regulatory
    corruption_gdp_drag: float = 0.005       # drag when corruption index < 0.5
    business_freedom_boost: float = 0.005    # boost from business freedom

    # Economy <- Demographics
    population_gdp_boost: float = 0.5        # labor force growth effect (Solow)
    aging_gdp_drag: float = 0.001            # drag when median age > 40

    # Finance <- Economy
    taylor_smoothing: float = 0.95           # interest rate smoothing (rho)
    exchange_rate_pressure: float = 0.00005  # currency pressure from trade deficit

    # Social <- Economy
    unemployment_unrest: float = 0.15        # unrest from unemployment > 5%
    inflation_unrest: float = 0.10           # unrest from inflation > 10%

    # Social <- Media
    disinformation_trust: float = 0.001      # trust erosion from disinformation

    # Social <- Finance
    stock_market_trust: float = 0.05         # trust from stock market performance

    # Climate <- Energy
    renewable_emission_reduction: float = 0.003  # emission reduction from renewables

    # Military <- Technology
    tech_military_boost: float = 0.0001      # strength boost from innovation

    # Geopolitics <- Military
    deterrence_decay_bonus: float = 0.005    # tension decay bonus from strength

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    def field_names(self) -> list[str]:
        return [f.name for f in fields(self)]


def save_coefficients(coefficients: Coefficients, path: str) -> None:
    """Save coefficients to a YAML file."""
    with open(path, "w") as f:
        yaml.dump(coefficients.to_dict(), f, default_flow_style=False, sort_keys=False)


def load_coefficients(path: str) -> Coefficients:
    """Load coefficients from a YAML file. Missing fields use defaults."""
    import warnings
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    valid_fields = {f.name for f in fields(Coefficients)}
    unknown = set(data.keys()) - valid_fields
    if unknown:
        warnings.warn(f"Unknown coefficient names in {path}: {unknown}. Check for typos.")
    return Coefficients(**{k: v for k, v in data.items() if k in valid_fields})
```

`tests/calibration/__init__.py`: empty file.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/calibration/test_coefficients.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add aisim/calibration/ tests/calibration/
git commit -m "feat: Coefficients dataclass with YAML serialization"
```

---

### Task 2: Wire Coefficients into WorldState and World

**Files:**
- Modify: `aisim/engine/ecs.py` — add coefficients attribute
- Modify: `aisim/world.py` — create and attach coefficients

- [ ] **Step 1: Write failing test**

Append to `tests/calibration/test_coefficients.py`:
```python
def test_worldstate_has_coefficients():
    from aisim.engine.ecs import WorldState
    ws = WorldState()
    assert ws.coefficients is not None
    assert ws.coefficients.military_gdp_drag == 0.002


def test_world_accepts_custom_coefficients():
    from aisim.world import World
    from aisim.calibration.coefficients import Coefficients
    custom = Coefficients(military_gdp_drag=0.005)
    world = World.from_scenario("scenarios/baseline.yaml", coefficients=custom)
    assert world.state.coefficients.military_gdp_drag == 0.005


def test_world_default_coefficients():
    from aisim.world import World
    world = World.from_scenario("scenarios/baseline.yaml")
    assert world.state.coefficients.military_gdp_drag == 0.002
```

- [ ] **Step 2: Add coefficients to WorldState**

Read `aisim/engine/ecs.py` first. Add to `WorldState.__init__`:
```python
from aisim.calibration.coefficients import Coefficients

class WorldState:
    def __init__(self) -> None:
        self._world_name: str = str(uuid.uuid4())
        esper.switch_world(self._world_name)
        self.coefficients: Coefficients = Coefficients()
```

- [ ] **Step 3: Update World to accept and pass coefficients**

Read `aisim/world.py` first. Changes:
- Add `coefficients: Coefficients | None = None` parameter to `__init__`
- After creating `self.state = WorldState()`, set `self.state.coefficients = coefficients or Coefficients()`
- Add `coefficients` parameter to `from_scenario` classmethod, pass through to `__init__`

```python
from aisim.calibration.coefficients import Coefficients

class World:
    def __init__(self, scenario, output_path=None, parquet_dir=None, coefficients=None):
        ...
        self.state = WorldState()
        if coefficients is not None:
            self.state.coefficients = coefficients
        ...

    @classmethod
    def from_scenario(cls, path, output_path=None, parquet_dir=None, coefficients=None):
        scenario = Scenario.load(path)
        return cls(scenario, output_path=output_path, parquet_dir=parquet_dir,
                   coefficients=coefficients)
```

- [ ] **Step 4: Run tests**

Run: `.venv/bin/pytest tests/calibration/ -v`
Expected: 9 passed

Run: `.venv/bin/pytest -v` — all existing tests still pass

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/ecs.py aisim/world.py tests/calibration/
git commit -m "feat: wire Coefficients into WorldState and World"
```

---

### Task 3: Replace hardcoded coefficients in Economics domain

**Files:**
- Modify: `aisim/domains/economics.py`

- [ ] **Step 1: Write failing test**

Append to `tests/test_cross_domain.py`:
```python
def test_custom_coefficients_change_gdp():
    """Different coefficients should produce different GDP."""
    from aisim.calibration.coefficients import Coefficients

    # Run with default military drag
    ws1 = WorldState()
    eid1 = _make_full_entity(ws1, spending_gdp_ratio=0.06, active_conflicts=0)
    domain1 = EconomicsDomain()
    graph1 = DependencyGraph()
    old_gdp1 = ws1.get_component(eid1, Economy).gdp
    domain1.update_continuous(ws1, dt=30.0, graph=graph1)
    growth1 = ws1.get_component(eid1, Economy).gdp - old_gdp1

    # Run with 5x military drag
    ws2 = WorldState()
    ws2.coefficients = Coefficients(military_gdp_drag=0.01)  # 5x default
    eid2 = _make_full_entity(ws2, spending_gdp_ratio=0.06, active_conflicts=0)
    domain2 = EconomicsDomain()
    graph2 = DependencyGraph()
    old_gdp2 = ws2.get_component(eid2, Economy).gdp
    domain2.update_continuous(ws2, dt=30.0, graph=graph2)
    growth2 = ws2.get_component(eid2, Economy).gdp - old_gdp2

    # Higher drag = lower growth
    assert growth2 < growth1
```

- [ ] **Step 2: Replace all 13 hardcoded values in economics.py**

Read the file first. In `update_continuous`, replace each hardcoded constant with `world.coefficients.X`. The key replacements:

```python
# Line 164: 0.002 → world.coefficients.military_gdp_drag
cross_domain -= world.coefficients.military_gdp_drag * excess_spending * econ.gdp * dt / 365.0

# Line 167: 0.01 → world.coefficients.war_gdp_drag
cross_domain -= world.coefficients.war_gdp_drag * mil.active_conflicts * econ.gdp * dt / 365.0

# Line 172: 0.003 → world.coefficients.energy_inflation_pass
econ.inflation += world.coefficients.energy_inflation_pass * (energy.energy_price_index - 1.0) * dt / 365.0

# Line 177: 0.02 → world.coefficients.unrest_gdp_drag
cross_domain -= world.coefficients.unrest_gdp_drag * social.unrest_level * econ.gdp * dt / 365.0

# Line 180: 0.03 → world.coefficients.instability_gdp_drag
cross_domain -= world.coefficients.instability_gdp_drag * (0.5 - social.stability_index) * econ.gdp * dt / 365.0

# Line 185: 0.15 → world.coefficients.tech_gdp_boost
cross_domain += world.coefficients.tech_gdp_boost * tech.innovation_index * tech.rd_spending_gdp * econ.gdp * dt / 365.0

# Line 187: 0.001 → world.coefficients.digital_infra_boost
cross_domain += world.coefficients.digital_infra_boost * tech.digital_infrastructure * econ.gdp * dt / 365.0

# Line 194: 0.004 → world.coefficients.interest_rate_gdp_drag
cross_domain -= world.coefficients.interest_rate_gdp_drag * (real_rate - 0.01) * econ.gdp * dt / 365.0

# Line 199: 0.005 → world.coefficients.climate_gdp_drag
cross_domain -= world.coefficients.climate_gdp_drag * climate.disaster_risk * econ.gdp * dt / 365.0

# Line 205: 0.005 → world.coefficients.corruption_gdp_drag
cross_domain -= world.coefficients.corruption_gdp_drag * (0.5 - reg.corruption_index) * econ.gdp * dt / 365.0

# Line 207: 0.005 → world.coefficients.business_freedom_boost
cross_domain += world.coefficients.business_freedom_boost * reg.business_freedom * econ.gdp * dt / 365.0

# Line 212: 0.5 → world.coefficients.population_gdp_boost
cross_domain += world.coefficients.population_gdp_boost * demo.growth_rate * econ.gdp * dt / 365.0

# Line 214: 0.001 → world.coefficients.aging_gdp_drag
cross_domain -= world.coefficients.aging_gdp_drag * (demo.median_age - 40) * econ.gdp * dt / 365.0
```

- [ ] **Step 3: Run tests**

Run: `.venv/bin/pytest tests/test_cross_domain.py -v` — all pass including new test
Run: `.venv/bin/pytest -v` — all existing tests still pass (defaults unchanged)

- [ ] **Step 4: Commit**

```bash
git add aisim/domains/economics.py tests/test_cross_domain.py
git commit -m "feat: wire 13 coefficients into EconomicsDomain from world.coefficients"
```

---

### Task 4: Replace hardcoded coefficients in remaining 5 domains

**Files:**
- Modify: `aisim/domains/finance.py` — 2 coefficients
- Modify: `aisim/domains/social.py` — 4 coefficients
- Modify: `aisim/domains/military.py` — 1 coefficient
- Modify: `aisim/domains/geopolitics.py` — 1 coefficient
- Modify: `aisim/domains/climate.py` — 1 coefficient

- [ ] **Step 1: Write failing test**

Append to `tests/test_cross_domain.py`:
```python
def test_taylor_smoothing_coefficient():
    """Custom taylor_smoothing should change interest rate dynamics."""
    from aisim.calibration.coefficients import Coefficients
    from aisim.domains.finance import FinanceDomain
    from aisim.engine.graph import DependencyGraph

    # Fast smoothing (rho=0.50 = very reactive)
    ws = WorldState()
    ws.coefficients = Coefficients(taylor_smoothing=0.50)
    eid = _make_full_entity(ws, interest_rate=0.01, inflation=0.10)
    domain = FinanceDomain()
    graph = DependencyGraph()
    domain.update_continuous(ws, dt=7.0, graph=graph)
    fast_rate = ws.get_component(eid, Finance).interest_rate

    # Slow smoothing (rho=0.99 = barely reactive)
    ws2 = WorldState()
    ws2.coefficients = Coefficients(taylor_smoothing=0.99)
    eid2 = _make_full_entity(ws2, interest_rate=0.01, inflation=0.10)
    domain2 = FinanceDomain()
    domain2.update_continuous(ws2, dt=7.0, graph=graph)
    slow_rate = ws2.get_component(eid2, Finance).interest_rate

    # Fast smoothing should move the rate more toward target
    assert fast_rate > slow_rate
```

- [ ] **Step 2: Replace in finance.py (2 coefficients)**

Read file first. Replace:
```python
# Taylor smoothing: 0.95 → world.coefficients.taylor_smoothing
# Also replace 0.05 with (1 - world.coefficients.taylor_smoothing)
rho = world.coefficients.taylor_smoothing
fin.interest_rate = rho * fin.interest_rate + (1 - rho) * target

# Exchange rate pressure: 0.00005 → world.coefficients.exchange_rate_pressure
fin.exchange_rate_index += world.coefficients.exchange_rate_pressure * deficit_ratio * dt
```

- [ ] **Step 3: Replace in social.py (4 coefficients)**

Read file first. In `update_continuous`, find the cross-domain reads and replace.

**CRITICAL: social.py has many occurrences of 0.05, 0.15, 0.10, 0.001 across handle_event and update_continuous. Only replace the SPECIFIC cross-domain coefficients in update_continuous. Match the FULL expression, not the bare constant. The handle_event magnitudes (protest +0.1 unrest, crackdown -0.15 unrest, etc.) are discrete event-response values, NOT cross-domain coupling coefficients — leave them hardcoded.**

```python
# unemployment_unrest: match FULL expression "(econ.unemployment - 0.05) * 0.15 * dt / 365.0"
# Replace the 0.15 multiplier ONLY (not the 0.05 threshold)
old: (econ.unemployment - 0.05) * 0.15 * dt / 365.0
new: (econ.unemployment - 0.05) * world.coefficients.unemployment_unrest * dt / 365.0

# inflation_unrest: match FULL expression "(econ.inflation - 0.10) * 0.10 * dt / 365.0"
# Replace the second 0.10 (multiplier), NOT the first (threshold)
old: (econ.inflation - 0.10) * 0.10 * dt / 365.0
new: (econ.inflation - 0.10) * world.coefficients.inflation_unrest * dt / 365.0

# disinformation_trust: match "media.disinformation_level * 0.001 * dt"
old: media.disinformation_level * 0.001 * dt
new: media.disinformation_level * world.coefficients.disinformation_trust * dt

# stock_market_trust: match "(finance.stock_market_index - 1.0) * 0.05 * dt / 365.0"
old: (finance.stock_market_index - 1.0) * 0.05 * dt / 365.0
new: (finance.stock_market_index - 1.0) * world.coefficients.stock_market_trust * dt / 365.0
```

- [ ] **Step 4: Replace in military.py (1 coefficient)**

```python
# tech_military_boost: 0.0001 → world.coefficients.tech_military_boost
mil.strength = min(mil.strength + world.coefficients.tech_military_boost * tech.innovation_index * dt, 1.0)
```

- [ ] **Step 5: Replace in geopolitics.py (1 coefficient)**

```python
# deterrence_decay_bonus: 0.005 → world.coefficients.deterrence_decay_bonus
bonus_decay = mil.strength * world.coefficients.deterrence_decay_bonus * dt
```

- [ ] **Step 6: Replace in climate.py (1 coefficient)**

```python
# renewable_emission_reduction: 0.003 → world.coefficients.renewable_emission_reduction
climate.co2_emissions *= (1 - world.coefficients.renewable_emission_reduction * energy.renewable_share * dt / 90.0)
```

- [ ] **Step 7: Write comprehensive wiring tests**

Append to `tests/test_cross_domain.py`:
```python
def test_all_22_coefficients_are_accessible():
    """Verify every coefficient field exists and has the expected default."""
    from aisim.calibration.coefficients import Coefficients
    c = Coefficients()
    expected_defaults = {
        "military_gdp_drag": 0.002, "war_gdp_drag": 0.01,
        "energy_inflation_pass": 0.003, "unrest_gdp_drag": 0.02,
        "instability_gdp_drag": 0.03, "tech_gdp_boost": 0.15,
        "digital_infra_boost": 0.001, "interest_rate_gdp_drag": 0.004,
        "climate_gdp_drag": 0.005, "corruption_gdp_drag": 0.005,
        "business_freedom_boost": 0.005, "population_gdp_boost": 0.5,
        "aging_gdp_drag": 0.001, "taylor_smoothing": 0.95,
        "exchange_rate_pressure": 0.00005, "unemployment_unrest": 0.15,
        "inflation_unrest": 0.10, "disinformation_trust": 0.001,
        "stock_market_trust": 0.05, "renewable_emission_reduction": 0.003,
        "tech_military_boost": 0.0001, "deterrence_decay_bonus": 0.005,
    }
    for name, expected in expected_defaults.items():
        actual = getattr(c, name)
        assert actual == expected, f"{name}: expected {expected}, got {actual}"
    assert len(expected_defaults) == 22


def test_each_coefficient_affects_simulation():
    """Spot check: changing each coefficient produces different output."""
    from aisim.calibration.coefficients import Coefficients
    from aisim.api import run

    # Run with defaults
    r_default = run("scenarios/baseline.yaml", ticks=30)
    usa_default = r_default.entity("usa").field("economy.gdp")

    # Run with ALL coefficients at 10x — should produce noticeably different GDP
    extreme = Coefficients(
        military_gdp_drag=0.02, war_gdp_drag=0.1,
        energy_inflation_pass=0.03, unrest_gdp_drag=0.2,
        instability_gdp_drag=0.3, tech_gdp_boost=1.5,
        digital_infra_boost=0.01, interest_rate_gdp_drag=0.04,
        climate_gdp_drag=0.05, corruption_gdp_drag=0.05,
        business_freedom_boost=0.05, population_gdp_boost=5.0,
        aging_gdp_drag=0.01, taylor_smoothing=0.5,
        exchange_rate_pressure=0.0005, unemployment_unrest=1.5,
        inflation_unrest=1.0, disinformation_trust=0.01,
        stock_market_trust=0.5, renewable_emission_reduction=0.03,
        tech_military_boost=0.001, deterrence_decay_bonus=0.05,
    )
    r_extreme = run("scenarios/baseline.yaml", ticks=30, coefficients=extreme)
    usa_extreme = r_extreme.entity("usa").field("economy.gdp")

    assert usa_extreme != usa_default, "Extreme coefficients should produce different GDP"
```

- [ ] **Step 8: Run all tests**

Run: `.venv/bin/pytest -v` — all tests pass (defaults unchanged = same behavior)

- [ ] **Step 9: Commit**

```bash
git add aisim/domains/finance.py aisim/domains/social.py aisim/domains/military.py aisim/domains/geopolitics.py aisim/domains/climate.py tests/test_cross_domain.py
git commit -m "feat: wire remaining 9 coefficients into finance, social, military, geopolitics, climate"
```

---

### Task 5: CLI + API integration

**Files:**
- Modify: `aisim/cli.py` — add `--coefficients` flag
- Modify: `aisim/api.py` — accept coefficients parameter

- [ ] **Step 1: Add --coefficients to CLI**

Read `aisim/cli.py`. Add to run subcommand parser:
```python
run_parser.add_argument("--coefficients", help="Path to coefficients YAML file")
```

In `_cmd_run`, before creating World:
```python
coefficients = None
if args.coefficients:
    from aisim.calibration.coefficients import load_coefficients
    coefficients = load_coefficients(args.coefficients)
```

Pass to `World.from_scenario(..., coefficients=coefficients)`.

- [ ] **Step 2: Update API**

Read `aisim/api.py`. Add `coefficients` parameter to `run()`:
```python
def run(scenario_path, ticks=None, output_path=None, parquet_dir=None, coefficients=None):
    world = World.from_scenario(scenario_path, output_path=output_path,
                                parquet_dir=parquet_dir, coefficients=coefficients)
    ...
```

- [ ] **Step 3: Test CLI with coefficients file**

Create a test coefficients file and verify:
```bash
echo "military_gdp_drag: 0.005" > /tmp/test_coeff.yaml
.venv/bin/python -m aisim run scenarios/baseline.yaml --ticks 30 -q --coefficients /tmp/test_coeff.yaml
```

- [ ] **Step 4: Run full test suite**

Run: `.venv/bin/pytest -v` — all pass

- [ ] **Step 5: Commit and tag**

```bash
git add aisim/cli.py aisim/api.py
git commit -m "feat: CLI --coefficients flag and API coefficients parameter"
```
