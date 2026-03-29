# AISim V0.4 — Real World Data, 30 Nations, Calibration

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace toy data with real World Bank/SIPRI-sourced numbers for ~30 major nations. Add a calibration system that compares simulation output against historical data. Proves the simulator runs on real numbers.

**Architecture:** Expands data files from 5 to 30 nations. Adds a calibration module that loads real historical data and computes drift scores against simulation output. No engine changes needed — just more data and a new analysis tool.

**Tech Stack:** Existing V0.3 stack. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-03-29-aisim-world-simulator-design.md` — Section 8 (Calibration)

---

## File Structure

```
aisim/
├── aisim/
│   ├── analysis/
│   │   └── calibration.py      # NEW: drift scoring, confidence rating
│   └── data/
│       └── loader.py            # MODIFY: handle 30 nations gracefully
├── data/
│   └── world_2026/
│       ├── nations.csv          # REPLACE: 30 nations with real data
│       ├── trade.csv            # REPLACE: ~60 major bilateral trade flows
│       ├── alliances.csv        # REPLACE: NATO, EU-economic, BRICS, SCO, etc.
│       └── profiles.csv         # REPLACE: 30 nations with estimated profiles
├── scenarios/
│   ├── sanctions_cascade.yaml   # UPDATE: works with 30 nations
│   └── baseline.yaml            # NEW: no events, pure baseline for calibration
├── tests/
│   ├── analysis/
│   │   └── test_calibration.py  # NEW
│   └── test_integration.py      # UPDATE: 30-nation tests
```

---

### Task 1: Real Nation Data (30 Countries)

**Files:**
- Replace: `data/world_2026/nations.csv`
- Replace: `data/world_2026/profiles.csv`

The 30 nations (by GDP, covering ~90% of world economy + geopolitically significant):
USA, China, Japan, Germany, India, UK, France, Italy, Brazil, Canada, Russia, South Korea, Australia, Spain, Mexico, Indonesia, Netherlands, Saudi Arabia, Turkey, Switzerland, Poland, Sweden, Belgium, Argentina, Norway, Israel, UAE, Egypt, Nigeria, South Africa.

Use real 2024-2025 data from World Bank / IMF. GDP in USD, inflation as decimal, unemployment as decimal, trade balance in USD, debt-to-GDP as ratio.

Behavior profiles estimated from geopolitical stances:
- aggression: based on military spending/GDP ratio and recent conflict involvement
- risk_tolerance: based on foreign policy assertiveness
- cooperation_bias: based on multilateral treaty participation
- economic_priority: based on trade openness

- [ ] **Step 1: Create nations.csv with 30 nations**

Real data (approximate 2024-2025 figures). All GDP in current USD.

- [ ] **Step 2: Create profiles.csv with 30 profiles**

Estimated behavior parameters (0.0-1.0 scale).

- [ ] **Step 3: Commit**

Commit: `git commit -m "feat: real-world data for 30 nations (World Bank/IMF 2024-2025)"`

---

### Task 2: Real Trade and Alliance Data

**Files:**
- Replace: `data/world_2026/trade.csv`
- Replace: `data/world_2026/alliances.csv`

Trade data: ~60 major bilateral trade relationships (top trading partners for each major economy). Volume in USD.

Alliance data: major alliances modeled as entities:
- NATO (military): USA, UK, France, Germany, Italy, Canada, Spain, Netherlands, Poland, Turkey, Norway, Belgium
- EU-Economic: Germany, France, Italy, Spain, Netherlands, Belgium, Poland, Sweden
- Five Eyes (intelligence): USA, UK, Canada, Australia (modeled as political alliance)
- BRICS (economic): Brazil, Russia, India, China, South Africa
- SCO (political): China, Russia, India (simplified)
- US-Japan (military): USA, Japan
- US-South Korea (military): USA, South Korea
- US-Israel (military): USA, Israel
- GCC (economic): Saudi Arabia, UAE

- [ ] **Step 1: Create trade.csv with ~60 relationships**
- [ ] **Step 2: Create alliances.csv**
- [ ] **Step 3: Commit**

Commit: `git commit -m "feat: real bilateral trade flows and alliance data for 30 nations"`

---

### Task 3: Calibration System

**Files:**
- Create: `aisim/analysis/calibration.py`
- Create: `tests/analysis/test_calibration.py`

The calibration system:
1. Takes a simulation result (final world state) and a "reality" dataset (CSV of actual values)
2. Computes per-entity, per-field drift: `drift = abs(simulated - actual) / actual`
3. Assigns confidence: green (<5%), yellow (5-20%), red (>20%)
4. Returns a CalibrationReport with per-entity scores

- [ ] **Step 1: Write failing tests**

`tests/analysis/test_calibration.py`:
```python
from aisim.analysis.calibration import CalibrationReport, compute_calibration


def test_calibration_perfect_match():
    simulated = {"usa": {"gdp": 25e12}, "russia": {"gdp": 1.9e12}}
    actual = {"usa": {"gdp": 25e12}, "russia": {"gdp": 1.9e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "green"
    assert report.get_drift("usa", "gdp") == 0.0


def test_calibration_small_drift():
    simulated = {"usa": {"gdp": 25.5e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "green"  # 2% drift


def test_calibration_medium_drift():
    simulated = {"usa": {"gdp": 28e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "yellow"  # 12% drift


def test_calibration_large_drift():
    simulated = {"usa": {"gdp": 35e12}}
    actual = {"usa": {"gdp": 25e12}}
    report = compute_calibration(simulated, actual)
    assert report.get_rating("usa", "gdp") == "red"  # 40% drift


def test_calibration_summary():
    simulated = {
        "usa": {"gdp": 25.5e12, "inflation": 0.035},
        "russia": {"gdp": 2.5e12},
    }
    actual = {
        "usa": {"gdp": 25e12, "inflation": 0.03},
        "russia": {"gdp": 1.9e12},
    }
    report = compute_calibration(simulated, actual)
    summary = report.summary()
    assert "green" in summary or "yellow" in summary or "red" in summary
```

- [ ] **Step 2: Implement calibration**

`aisim/analysis/calibration.py`:
```python
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CalibrationEntry:
    entity: str
    field: str
    simulated: float
    actual: float
    drift: float
    rating: str  # "green", "yellow", "red"


class CalibrationReport:
    def __init__(self) -> None:
        self._entries: list[CalibrationEntry] = []
        self._lookup: dict[tuple[str, str], CalibrationEntry] = {}

    def add(self, entry: CalibrationEntry) -> None:
        self._entries.append(entry)
        self._lookup[(entry.entity, entry.field)] = entry

    def get_drift(self, entity: str, field: str) -> float:
        entry = self._lookup.get((entity, field))
        return entry.drift if entry else -1.0

    def get_rating(self, entity: str, field: str) -> str:
        entry = self._lookup.get((entity, field))
        return entry.rating if entry else "unknown"

    def summary(self) -> str:
        lines = []
        green = sum(1 for e in self._entries if e.rating == "green")
        yellow = sum(1 for e in self._entries if e.rating == "yellow")
        red = sum(1 for e in self._entries if e.rating == "red")
        lines.append(f"Calibration: {green} green, {yellow} yellow, {red} red ({len(self._entries)} total)")
        for e in sorted(self._entries, key=lambda x: -x.drift):
            lines.append(f"  [{e.rating:6s}] {e.entity}.{e.field}: "
                         f"sim={e.simulated:.2e} actual={e.actual:.2e} drift={e.drift:.1%}")
        return "\n".join(lines)


def _rate_drift(drift: float) -> str:
    if drift < 0.05:
        return "green"
    elif drift < 0.20:
        return "yellow"
    return "red"


def compute_calibration(
    simulated: dict[str, dict[str, float]],
    actual: dict[str, dict[str, float]],
) -> CalibrationReport:
    report = CalibrationReport()
    for entity, fields in actual.items():
        sim_fields = simulated.get(entity, {})
        for field_name, actual_value in fields.items():
            sim_value = sim_fields.get(field_name)
            if sim_value is None or actual_value == 0:
                continue
            drift = abs(sim_value - actual_value) / abs(actual_value)
            report.add(CalibrationEntry(
                entity=entity, field=field_name,
                simulated=sim_value, actual=actual_value,
                drift=drift, rating=_rate_drift(drift),
            ))
    return report
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/analysis/test_calibration.py -v`
Commit: `git commit -m "feat: calibration system with drift scoring and confidence ratings"`

---

### Task 4: Updated Scenarios + Integration

**Files:**
- Update: `scenarios/sanctions_cascade.yaml` — works with 30 nations
- Create: `scenarios/baseline.yaml` — no events, pure baseline run
- Update: `tests/test_integration.py` — 30-nation tests

- [ ] **Step 1: Create baseline.yaml**

```yaml
name: "Baseline (no events)"
start_date: "2026-01-01"
duration_ticks: 365
base_data: "data/world_2026"
events: []
outputs:
  - entity: "usa"
    fields: ["economy.gdp"]
  - entity: "china"
    fields: ["economy.gdp"]
  - entity: "russia"
    fields: ["economy.gdp"]
```

- [ ] **Step 2: Verify sanctions_cascade.yaml still works with 30 nations**

The existing YAML references usa, russia, eu — all still present. Should work without changes.

- [ ] **Step 3: Add integration tests**

```python
def test_thirty_nation_baseline():
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    world.run()
    from aisim.components.economy import Economy
    # Verify all 30 nations have positive GDP after baseline run
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None
        assert econ.gdp > 0, f"{name} has non-positive GDP: {econ.gdp}"


def test_thirty_nation_sanctions():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.quiet = True
    world.run()
    from aisim.components.economy import Economy
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None
        assert econ.gdp > 0


def test_calibration_cli():
    """Run baseline and check calibration against initial data."""
    from aisim.analysis.calibration import compute_calibration
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    # Capture initial state as "actual"
    actual = {}
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        actual[name] = {"gdp": econ.gdp}
    # Run for 30 days (short)
    world.scenario.duration_ticks = 30
    world.run()
    # Get simulated state
    simulated = {}
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        simulated[name] = {"gdp": econ.gdp}
    report = compute_calibration(simulated, actual)
    # After only 30 days, drift should be small for most nations
    assert report.get_drift("usa", "gdp") < 0.10  # less than 10% drift
```

- [ ] **Step 4: Run full suite, commit, tag**

Run: `.venv/bin/pytest -v`
Run: `.venv/bin/python -m aisim run scenarios/sanctions_cascade.yaml --ticks 60 -q`
Commit: `git commit -m "feat: 30-nation scenarios with baseline and calibration integration"`
Tag: `git tag v0.4.0`
