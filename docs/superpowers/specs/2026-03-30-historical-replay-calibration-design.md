# Historical Replay + Auto-Calibration System

**Design Spec v1.0 — 2026-03-30**

## 1. Overview

A three-stage pipeline that replays historical events through the simulator, auto-calibrates coefficients against real-world data using Bayesian optimization, and then projects forward from a calibrated present state.

```
Stage 1: REPLAY            Stage 2: CALIBRATE           Stage 3: PROJECT
Load 2020 snapshot         Compare sim vs actual         Continue from
Play real events           Bayesian optimizer            calibrated state
2020 → 2025                tunes 25 coefficients         into future
                           Flags structural gaps
                           50-150 iterations (~1hr)
```

**Purpose:** Make the simulator trustworthy. The historical replay proves the model can explain the past. Auto-calibration tunes it to match reality. Structural gap detection tells you where the model needs expansion. Forward projection from calibrated state gives the most accurate possible scenario exploration.

## 2. Data Architecture

```
data/
├── snapshots/
│   ├── world_2020/              # Initial state (World Bank 2020 data)
│   │   ├── nations.csv
│   │   ├── trade.csv
│   │   └── ... (all 11 domain CSVs)
│   ├── world_2022/              # Mid-point calibration target
│   └── world_2025/              # Primary calibration target (actual data)
│
├── events/                      # Hierarchical event database
│   ├── 2020/
│   │   ├── covid.yaml
│   │   ├── oil_crash.yaml
│   │   └── us_china_trade.yaml
│   ├── 2021/
│   │   ├── myanmar_coup.yaml
│   │   ├── afghanistan.yaml
│   │   └── supply_chain.yaml
│   ├── 2022/
│   │   ├── ukraine_war/
│   │   │   ├── invasion.yaml
│   │   │   ├── sanctions_wave1.yaml
│   │   │   ├── sanctions_wave2.yaml
│   │   │   ├── energy_crisis_eu.yaml
│   │   │   └── military_details.yaml
│   │   ├── sri_lanka_collapse.yaml
│   │   └── uk_crisis.yaml
│   ├── 2023/
│   │   ├── svb_collapse.yaml
│   │   ├── sudan_war.yaml
│   │   ├── israel_gaza/
│   │   │   ├── october7.yaml
│   │   │   ├── ground_operation.yaml
│   │   │   └── red_sea_houthis.yaml
│   │   └── argentina_milei.yaml
│   ├── 2024/
│   │   ├── iran_israel.yaml
│   │   ├── eu_ai_act.yaml
│   │   ├── us_election.yaml
│   │   └── syria_falls.yaml
│   ├── 2025/
│   │   ├── trump_tariffs.yaml
│   │   ├── ai_boom.yaml
│   │   ├── brics_expansion.yaml
│   │   └── russia_budget.yaml
│   └── 2026/
│       ├── january/
│       │   └── chip_war_escalation.yaml
│       ├── february/
│       │   └── ukraine_year5.yaml
│       └── march/
│           └── global_debt_100pct.yaml
│
├── world_2026/                  # Current data (existing)
│
└── calibration/
    ├── coefficients.yaml        # Optimized coefficient values
    ├── confidence.yaml          # Per-coefficient uncertainty bounds
    ├── gaps.yaml                # Structural gap report
    └── runs.duckdb              # Calibration run history
```

### Event File Format

Each YAML file contains a list of events. The loader recursively reads all files under a date range, merges them, and sorts by tick.

```yaml
# events/2022/ukraine_war/invasion.yaml
metadata:
  description: "Russia-Ukraine War — Invasion Phase"
  source: "ACLED, Reuters, SIPRI"

events:
  - tick: 785       # Feb 24, 2022 (day offset from Jan 1, 2020)
    type: "war_declared"
    source: "russia"
    target: "ukraine"
    payload:
      theater: "eastern_europe"
      intensity: "full_scale"

  - tick: 786
    type: "sanction_imposed"
    source: "usa"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["finance", "technology", "energy"]

  - tick: 787
    type: "sanction_imposed"
    source: "uk"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["finance", "oligarchs"]

  - tick: 790
    type: "sanction_imposed"
    source: "germany"
    target: "russia"
    payload:
      severity: "moderate"
      sectors: ["energy"]
      note: "Nord Stream dependency limits severity"
```

### Social Media / Trend Events

```yaml
# events/2025/ai_boom.yaml
events:
  - tick: 1826      # Jan 2025
    type: "social_media_trend"
    source: "usa"
    target: null
    payload:
      topic: "ai_job_displacement"
      intensity: 0.6
      effect: { unrest: 0.03, disinformation: 0.05 }

  - tick: 1850
    type: "tech_breakthrough"
    source: "usa"
    target: null
    payload:
      name: "AI infrastructure boom"
      investment: 700e9
```

### New Event Types Needed

Events that don't have handlers yet — these are structural gaps to implement:

| Event Type | Needed For | Handler Domains |
|-----------|-----------|----------------|
| `pandemic` | COVID-19 | Economics (GDP shock), Demographics (mortality), Social (lockdown unrest) |
| `coup` | Myanmar 2021 | Geopolitics (tension), Military (conflict), Social (stability collapse) |
| `financial_crisis` | SVB 2023, Sri Lanka | Finance (bank run), Economics (credit freeze), Social (trust collapse) |
| `trade_war` | US-China tariffs | Economics (trade volume reduction), Regulatory (tariff change) |
| `social_media_trend` | Ongoing | Media (disinformation), Social (unrest/trust shifts) |
| `regime_change` | Syria 2024 | Geopolitics (alliances shift), Military (ceasefire or new conflict) |
| `infrastructure_investment` | AI boom, Belt & Road | Technology (innovation boost), Economics (GDP stimulus) |

## 3. Coefficient System

### Central Coefficients Dataclass

```python
@dataclass
class Coefficients:
    # Economy ← Military
    military_gdp_drag: float = 0.002
    war_gdp_drag: float = 0.01

    # Economy ← Energy
    energy_inflation_pass: float = 0.003

    # Economy ← Social
    unrest_gdp_drag: float = 0.02
    instability_gdp_drag: float = 0.03

    # Economy ← Technology
    tech_gdp_boost: float = 0.15
    digital_infra_boost: float = 0.001

    # Economy ← Finance
    interest_rate_gdp_drag: float = 0.004

    # Economy ← Climate
    climate_gdp_drag: float = 0.005

    # Economy ← Regulatory
    corruption_gdp_drag: float = 0.005
    business_freedom_boost: float = 0.005

    # Economy ← Demographics
    population_gdp_boost: float = 0.5
    aging_gdp_drag: float = 0.001

    # Finance ← Economy
    taylor_smoothing: float = 0.95
    exchange_rate_pressure: float = 0.00005

    # Social ← Economy
    unemployment_unrest: float = 0.15
    inflation_unrest: float = 0.10

    # Social ← Media
    disinformation_trust: float = 0.001

    # Social ← Finance
    stock_market_trust: float = 0.05

    # Climate ← Energy
    renewable_emission_reduction: float = 0.003

    # Military ← Technology
    tech_military_boost: float = 0.0001

    # Geopolitics ← Military
    deterrence_decay_bonus: float = 0.005
```

### Storage

- Serialized as YAML: `calibration/coefficients.yaml`
- Loaded at World init: `World.from_scenario(path, coefficients=coeff)`
- Domains read from `self.coefficients.military_gdp_drag` instead of hardcoded `0.002`
- Default values = current hardcoded values (backward compatible)

### Search Bounds

Each coefficient gets ±50% of default for the optimizer:

```python
SEARCH_BOUNDS = {
    "military_gdp_drag": (0.001, 0.003),
    "war_gdp_drag": (0.005, 0.015),
    "energy_inflation_pass": (0.0015, 0.0045),
    # ... for all 22 coefficients
}
```

## 4. Bayesian Optimizer

### Objective Function

```python
def objective(coefficient_values: list[float]) -> float:
    """One simulation run. Returns weighted drift score (lower = better)."""
    coefficients = Coefficients(**dict(zip(PARAM_NAMES, coefficient_values)))

    world = World.from_scenario(
        replay_scenario_path,
        coefficients=coefficients,
    )
    world.quiet = True
    world.run()  # 2020 → 2025

    # Compare against calibration targets
    drift = compute_weighted_drift(world, targets)
    return drift
```

### Weighted Drift Scoring

```python
def compute_weighted_drift(world, targets):
    # Field weights (GDP matters most)
    FIELD_WEIGHTS = {
        "gdp": 3.0,
        "inflation": 2.0,
        "unemployment": 2.0,
        "trade_balance": 1.5,
        "stability_index": 1.5,
        "unrest_level": 1.0,
        "interest_rate": 1.0,
        "population": 0.5,
    }

    # Nation weights (larger economies matter more)
    # Weight = sqrt(GDP) normalized — gives G20 ~80% of total weight

    total_drift = 0
    for nation, fields in targets.items():
        for field, actual in fields.items():
            simulated = get_field(world, nation, field)
            drift = abs(simulated - actual) / abs(actual)
            weight = FIELD_WEIGHTS.get(field, 1.0) * nation_weight(nation)
            total_drift += drift * weight
    return total_drift
```

### Optimization Loop

```python
from skopt import gp_minimize

result = gp_minimize(
    func=objective,
    dimensions=search_space,     # 22 (low, high) bounds
    n_calls=100,                 # max iterations
    n_random_starts=10,          # initial random exploration
    random_state=42,             # reproducible
    verbose=True,
)

optimized_coefficients = result.x
confidence_bounds = extract_confidence(result)
```

### Structural Gap Detection

After optimization converges:

```python
for nation in all_nations:
    drift = per_nation_drift[nation]
    if drift > 0.20:  # >20% despite optimization
        # Find WHEN the divergence started
        tick_of_divergence = find_divergence_point(nation, run_history)
        # Find WHICH field diverges most
        worst_field = max(field_drifts[nation], key=field_drifts[nation].get)

        gaps.append(StructuralGap(
            nation=nation,
            field=worst_field,
            drift=drift,
            divergence_tick=tick_of_divergence,
            diagnosis=f"{nation} {worst_field} diverges at tick {tick_of_divergence}. "
                      f"Current equations cannot explain {drift:.0%} drift. "
                      f"Likely needs new event handler or equation.",
        ))
```

## 5. Event Database Loader

### Recursive YAML Loading

```python
def load_event_timeline(
    events_dir: str,
    start_date: str,    # "2020-01-01"
    end_date: str,      # "2025-12-31"
) -> list[SimEvent]:
    """Recursively load all YAML files under events_dir, filter by date range."""
    all_events = []
    for yaml_file in recursive_glob(events_dir, "*.yaml"):
        data = yaml.safe_load(open(yaml_file))
        events_list = data.get("events", data if isinstance(data, list) else [])
        for event_def in events_list:
            tick = event_def["tick"]
            if start_tick <= tick <= end_tick:
                all_events.append(parse_event(event_def))
    return sorted(all_events, key=lambda e: (e.time, e.priority))
```

### New Event Handlers

Each new event type needs a handler in the relevant domain. Pattern:

```python
# In economics.py handle_event:
if event.event_type == "pandemic":
    econ = world.get_component(event.source, Economy)
    if econ:
        shock = event.payload.get("gdp_shock", -0.05)
        old_gdp = econ.gdp
        econ.gdp *= (1 + shock)
        # record StateChange...

# In social.py handle_event:
if event.event_type == "social_media_trend":
    social = world.get_component(event.source, Social)
    if social:
        effects = event.payload.get("effect", {})
        social.unrest_level = min(social.unrest_level + effects.get("unrest", 0), 1.0)
```

## 6. CLI Commands

```bash
# Historical replay (no optimization, just check drift)
python -m aisim replay \
  --start data/snapshots/world_2020 \
  --events events/ \
  --target data/snapshots/world_2025

# Auto-calibrate
python -m aisim calibrate \
  --start data/snapshots/world_2020 \
  --events events/ \
  --target data/snapshots/world_2025 \
  --mid-targets data/snapshots/world_2022 \
  --max-iterations 100 \
  --output calibration/

# Forward projection with calibrated coefficients
python -m aisim run scenarios/sanctions_cascade.yaml \
  --coefficients calibration/coefficients.yaml

# Add today's events and re-run
# (just add a new YAML file to events/2026/march/ and re-run)
```

## 7. Dashboard Integration

- New "Calibration" section:
  - Coefficient confidence heatmap (green = tight bounds, red = loose)
  - Per-nation drift scores after calibration
  - Structural gap list with diagnoses
- Scenario runs auto-load calibrated coefficients when available
- Toggle: "Calibrated" vs "Default" coefficients for comparison
- Historical replay visualization: simulated vs actual trajectories overlaid

## 8. Implementation Order

| Step | What | Depends On |
|------|------|-----------|
| 1 | Coefficients dataclass + YAML serialization | Nothing |
| 2 | Wire coefficients into all 11 domains (replace hardcoded values) | Step 1 |
| 3 | Event database loader (recursive YAML) | Nothing |
| 4 | New event type handlers (pandemic, coup, financial_crisis, etc.) | Step 3 |
| 5 | Historical 2020 snapshot (World Bank API for 2020) | Nothing |
| 6 | Curated event timeline 2020-2026 (~50-100 events) | Step 3 |
| 7 | Replay CLI command | Steps 2, 3, 5, 6 |
| 8 | Bayesian optimizer + calibration loop | Steps 2, 7 |
| 9 | Structural gap detection | Step 8 |
| 10 | Dashboard calibration tab | Step 8 |

Steps 1, 3, 5 can run in parallel. Steps 2, 4, 6 can run in parallel after their dependencies.

## 9. Dependencies

- `scikit-optimize` (skopt) — Bayesian optimization. pip installable.
- `duckdb` — already installed, for calibration run storage.
- `wbgapi` — already installed, for 2020 historical snapshot.

## 10. Constraints

- Runs on laptop. 100 iterations × ~30s = ~50 minutes for calibration.
- No paid API calls. All data from World Bank API (free) + curated events.
- Calibration results persist to disk. Run once, use forever (until model changes).
