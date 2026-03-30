# Historical Replay + Auto-Calibration System

**Design Spec v2.0 — 2026-03-30**

## 1. Overview

A three-stage pipeline that replays historical events through the simulator, auto-calibrates coefficients against real-world data using Bayesian optimization, and then projects forward from a calibrated present state.

```
Stage 1: REPLAY            Stage 2: CALIBRATE           Stage 3: PROJECT
Load 2020 snapshot         Two-stage optimization:       Continue from
Play real events           (a) Sensitivity sweep         calibrated state
2020 -> 2025               (b) forest_minimize top 8-10  into future
                           200 calls ~ 2hrs
                           Flags structural gaps
```

**Purpose:** Make the simulator trustworthy. The historical replay proves the model can explain the past. Auto-calibration tunes it to match reality. Structural gap detection tells you where the model needs expansion. Forward projection from calibrated state gives the most accurate possible scenario exploration.

## 2. Data Architecture

```
data/
  snapshots/
    world_2020/              # Initial state (World Bank 2020 data)
      nations.csv
      trade.csv
      ... (all 11 domain CSVs)
    world_2022/              # Mid-point calibration target
    world_2025/              # Primary calibration target (actual data)

  events/                    # Hierarchical event database (year-level only)
    2020/
      covid.yaml
      oil_crash.yaml
      us_china_trade.yaml
    2021/
      myanmar_coup.yaml
      afghanistan.yaml
      supply_chain.yaml
    2022/
      ukraine_war/
        invasion.yaml
        sanctions_wave1.yaml
        sanctions_wave2.yaml
        energy_crisis_eu.yaml
        military_details.yaml
      sri_lanka_collapse.yaml
      uk_crisis.yaml
    2023/
      svb_collapse.yaml
      sudan_war.yaml
      israel_gaza/
        october7.yaml
        ground_operation.yaml
        red_sea_houthis.yaml
      argentina_milei.yaml
    2024/
      iran_israel.yaml
      eu_ai_act.yaml
      us_election.yaml
      syria_falls.yaml
    2025/
      trump_tariffs.yaml
      ai_boom.yaml
      brics_expansion.yaml
      russia_budget.yaml
    2026/
      chip_war_escalation.yaml
      ukraine_year5.yaml
      global_debt_100pct.yaml

  world_2026/                # Current data (existing)

  calibration/
    coefficients.yaml        # Optimized coefficient values
    confidence.yaml          # Per-coefficient sensitivity results
    gaps.yaml                # Structural gap report
    runs.jsonl               # Calibration run history (one JSON object per line)
```

Note on directory structure: events are organized by year only, no month subdirectories. Files within a year directory use descriptive names. Subdirectories within a year (e.g. `ukraine_war/`) are allowed for grouping related event files.

### 2.1 Event File Format

Each YAML file contains a list of events. Events use a canonical `date` field in `"YYYY-MM-DD"` format. The loader converts dates to tick offsets: `tick = (date - start_date).days`. Raw `tick` integer offsets are accepted as a fallback for backward compatibility.

```yaml
# events/2022/ukraine_war/invasion.yaml
metadata:
  description: "Russia-Ukraine War -- Invasion Phase"
  source: "ACLED, Reuters, SIPRI"

events:
  - date: "2022-02-24"
    type: "war_declared"
    source: "russia"
    target: "ukraine"
    payload:
      theater: "eastern_europe"
      intensity: "full_scale"

  - date: "2022-02-25"
    type: "sanction_imposed"
    source: "usa"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["finance", "technology", "energy"]

  - date: "2022-02-26"
    type: "sanction_imposed"
    source: "uk"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["finance", "oligarchs"]

  - date: "2022-03-01"
    type: "sanction_imposed"
    source: "germany"
    target: "russia"
    payload:
      severity: "moderate"
      sectors: ["energy"]
      note: "Nord Stream dependency limits severity"
```

### 2.2 Social Media / Trend Events

```yaml
# events/2025/ai_boom.yaml
events:
  - date: "2025-01-01"
    type: "social_media_trend"
    source: "usa"
    target: null
    payload:
      topic: "ai_job_displacement"
      intensity: 0.6
      effect: { unrest: 0.03, disinformation: 0.05 }

  - date: "2025-01-25"
    type: "tech_breakthrough"
    source: "usa"
    target: null
    payload:
      name: "AI infrastructure boom"
      investment: 700e9
```

### 2.3 New Event Types Needed

Events that do not have handlers yet -- these are structural gaps to implement:

| Event Type | Needed For | Handler Domains |
|-----------|-----------|----------------|
| `pandemic` | COVID-19 | Economics (GDP shock), Demographics (mortality), Social (lockdown unrest) |
| `coup` | Myanmar 2021 | Geopolitics (tension), Military (conflict), Social (stability collapse) |
| `financial_crisis` | SVB 2023, Sri Lanka | Finance (bank run), Economics (credit freeze), Social (trust collapse) |
| `trade_war` | US-China tariffs | Economics (trade volume reduction), Regulatory (tariff change) |
| `social_media_trend` | Ongoing | Media (disinformation), Social (unrest/trust shifts) |
| `regime_change` | Syria 2024 | Geopolitics (alliances shift), Military (ceasefire or new conflict) |
| `infrastructure_investment` | AI boom, Belt & Road | Technology (innovation boost), Economics (GDP stimulus) |

### 2.4 Conflicting Same-Tick Events

When multiple events resolve to the same tick, they are processed in YAML file order (files sorted alphabetically by path, events within a file in list order). A warning is logged when two events target the same nation on the same tick:

```
WARNING: 2 events target 'russia' at tick 786: sanction_imposed (usa), sanction_imposed (uk)
         Processing in file order. Effects are additive.
```

This is documented behavior, not an error. Effects are additive.

### 2.5 Entity Name Validation and Aliases

Before simulation, the loader validates all `source` and `target` names in event files against the entity registry. An alias table handles common alternative names:

```python
NAME_ALIASES = {
    "united_states": "usa",
    "united_kingdom": "uk",
    "peoples_republic_of_china": "china",
    "south_korea": "south_korea",
    "republic_of_korea": "south_korea",
    "russian_federation": "russia",
    "saudi_arabia": "saudi_arabia",
    "kingdom_of_saudi_arabia": "saudi_arabia",
    "uae": "uae",
    "united_arab_emirates": "uae",
}
```

Validation step runs at load time. If a name is not found in the registry and not in the alias table, the loader raises `ValueError` listing all unresolved names before simulation starts.

## 3. Coefficient System

### 3.1 Central Coefficients Dataclass

There are 22 tunable coefficients. Each maps to a hardcoded constant in the current domain code.

```python
@dataclass
class Coefficients:
    """Central store for all cross-domain coupling coefficients.

    Default values match the current hardcoded values in each domain,
    ensuring backward compatibility when no calibration has been run.
    """

    # Economy <- Military (economics.py:164)
    military_gdp_drag: float = 0.002
    # Economy <- Military (economics.py:167)
    war_gdp_drag: float = 0.01

    # Economy <- Energy (economics.py:172)
    energy_inflation_pass: float = 0.003

    # Economy <- Social (economics.py:177)
    unrest_gdp_drag: float = 0.02
    # Economy <- Social (economics.py:180)
    instability_gdp_drag: float = 0.03

    # Economy <- Technology (economics.py:185)
    tech_gdp_boost: float = 0.15
    # Economy <- Technology (economics.py:187)
    digital_infra_boost: float = 0.001

    # Economy <- Finance (economics.py:194)
    interest_rate_gdp_drag: float = 0.004

    # Economy <- Climate (economics.py:199)
    climate_gdp_drag: float = 0.005

    # Economy <- Regulatory (economics.py:205)
    corruption_gdp_drag: float = 0.005
    # Economy <- Regulatory (economics.py:207)
    business_freedom_boost: float = 0.005

    # Economy <- Demographics (economics.py:212)
    population_gdp_boost: float = 0.5
    # Economy <- Demographics (economics.py:214)
    aging_gdp_drag: float = 0.001

    # Finance <- Economy (finance.py:107) -- Taylor rule smoothing rho
    taylor_smoothing: float = 0.95
    # Finance <- Economy (finance.py:120)
    exchange_rate_pressure: float = 0.00005

    # Social <- Economy (social.py:175)
    unemployment_unrest: float = 0.15
    # Social <- Economy (social.py:188)
    inflation_unrest: float = 0.10

    # Social <- Media (social.py:261)
    disinformation_trust: float = 0.001

    # Social <- Finance (social.py:276)
    stock_market_trust: float = 0.05

    # Climate <- Energy (climate.py:103)
    renewable_emission_reduction: float = 0.003

    # Military <- Technology (military domain)
    tech_military_boost: float = 0.0001

    # Geopolitics <- Military (geopolitics.py:142)
    deterrence_decay_bonus: float = 0.005
```

### 3.2 Storage on World

Coefficients are stored directly on the `World` object. Domains access them via `world.coefficients.<name>`. No domain constructor changes are needed.

```python
# In World.__init__:
self.coefficients = coefficients or Coefficients()

# In World.from_scenario:
@classmethod
def from_scenario(cls, path: str, coefficients: Coefficients | None = None,
                  output_path: str | None = None,
                  parquet_dir: str | None = None) -> "World":
    scenario = Scenario.load(path)
    return cls(scenario, coefficients=coefficients,
               output_path=output_path, parquet_dir=parquet_dir)
```

Domain code changes -- replace hardcoded constants with coefficient lookups. The `world` parameter already passed to `update_continuous` and `handle_event` gives access:

```python
# economics.py update_continuous, before:
cross_domain -= 0.002 * excess_spending * econ.gdp * dt / 365.0

# after (world is available as the WorldState parameter):
cross_domain -= world.coefficients.military_gdp_drag * excess_spending * econ.gdp * dt / 365.0
```

Note: `WorldState` needs a `coefficients` attribute added. `World.__init__` sets `self.state.coefficients = self.coefficients` so domains can access it from the `world: WorldState` parameter they already receive.

Serialization:

```yaml
# calibration/coefficients.yaml
military_gdp_drag: 0.0018
war_gdp_drag: 0.012
energy_inflation_pass: 0.0025
# ... all 22 values
```

Loading:

```python
import yaml
coefficients = Coefficients(**yaml.safe_load(open("calibration/coefficients.yaml")))
```

### 3.3 Search Bounds

Bounds are defined per-coefficient based on economic meaning, not a mechanical +/-50%:

```python
SEARCH_BOUNDS = {
    # Economy <- Military: Dunne-Tian range 0.1-0.3pp drag
    "military_gdp_drag":          (0.001, 0.004),
    # War drag: 0.5-2% per conflict (literature range)
    "war_gdp_drag":               (0.005, 0.020),
    # Energy-inflation passthrough: IMF estimates 0.1-0.5pp per 10% price rise
    "energy_inflation_pass":      (0.001, 0.006),
    # Alesina-Perotti unrest effect: 1-4% drag at full unrest
    "unrest_gdp_drag":            (0.01, 0.04),
    # Barro instability drag: 1-5% when unstable
    "instability_gdp_drag":       (0.01, 0.05),
    # Griliches R&D elasticity: 0.05-0.30
    "tech_gdp_boost":             (0.05, 0.30),
    # Digital infrastructure: small additive (0.05-0.2%)
    "digital_infra_boost":        (0.0005, 0.002),
    # IS-LM interest rate drag: 0.2-0.6pp per 1pp real rate
    "interest_rate_gdp_drag":     (0.002, 0.006),
    # DICE climate drag: 0.2-1% per unit risk
    "climate_gdp_drag":           (0.002, 0.010),
    # Mauro corruption drag: 0.2-1%
    "corruption_gdp_drag":        (0.002, 0.010),
    # Business freedom: 0.2-1% boost
    "business_freedom_boost":     (0.002, 0.010),
    # Solow labor force: 0.2-0.8 elasticity
    "population_gdp_boost":       (0.2, 0.8),
    # Aging drag: 0.05-0.2% per year above threshold
    "aging_gdp_drag":             (0.0005, 0.002),
    # Taylor smoothing rho: 0.85-0.99 (must stay close to 1)
    "taylor_smoothing":           (0.85, 0.99),
    # Exchange rate pressure: order of magnitude search
    "exchange_rate_pressure":     (0.00001, 0.0001),
    # Unemployment unrest: 5-25% of excess unemployment maps to unrest
    "unemployment_unrest":        (0.05, 0.25),
    # Inflation unrest: 5-20% of excess inflation maps to unrest
    "inflation_unrest":           (0.05, 0.20),
    # Disinformation trust erosion: 0.05-0.2% per unit
    "disinformation_trust":       (0.0005, 0.002),
    # Stock market trust: 2-8% wealth effect
    "stock_market_trust":         (0.02, 0.08),
    # Renewable emission reduction: 0.1-0.5% per unit share
    "renewable_emission_reduction": (0.001, 0.005),
    # Tech military boost: small (0.005-0.02%)
    "tech_military_boost":        (0.00005, 0.0002),
    # Deterrence decay: 0.2-1% bonus
    "deterrence_decay_bonus":     (0.002, 0.010),
}
```

## 4. Bayesian Optimizer

### 4.1 Two-Stage Optimization

Optimizing all 22 parameters simultaneously is impractical -- GP surrogates scale poorly with dimensionality, and 100 iterations is insufficient for 22-dimensional space. Instead, a two-stage approach:

**Stage A: Sensitivity Sweep (40 calls)**

Run 40 random parameter configurations across the full 22-dimensional space. For each coefficient, compute its rank correlation (Spearman rho) with the objective value across all 40 runs. Select the top 8-10 coefficients with the highest absolute correlation. Fix the remaining coefficients at their default values.

```python
import numpy as np
from scipy.stats import spearmanr

def sensitivity_sweep(n_samples: int = 40) -> list[str]:
    """Identify the 8-10 most impactful coefficients."""
    param_names = list(SEARCH_BOUNDS.keys())
    samples = []
    objectives = []

    for _ in range(n_samples):
        values = {
            name: np.random.uniform(lo, hi)
            for name, (lo, hi) in SEARCH_BOUNDS.items()
        }
        obj = run_objective(values)
        samples.append(values)
        objectives.append(obj)

    # Rank correlation per coefficient
    rankings = {}
    for name in param_names:
        param_values = [s[name] for s in samples]
        rho, _ = spearmanr(param_values, objectives)
        rankings[name] = abs(rho)

    # Select top 8-10 by absolute correlation
    sorted_params = sorted(rankings.items(), key=lambda x: x[1], reverse=True)
    active_params = [name for name, _ in sorted_params[:10]]

    log_sensitivity_results(sorted_params)
    return active_params
```

**Stage B: Forest-Based Optimization (160 calls)**

Optimize only the active coefficients using `skopt.forest_minimize` (random forest surrogate). Random forests handle discontinuities and non-smooth objective landscapes better than GP surrogates.

```python
from skopt import forest_minimize
from skopt.space import Real

def optimize(active_params: list[str]) -> dict[str, float]:
    """Optimize active coefficients, fix rest at defaults."""
    defaults = Coefficients()
    fixed = {
        name: getattr(defaults, name)
        for name in SEARCH_BOUNDS
        if name not in active_params
    }

    search_space = [
        Real(SEARCH_BOUNDS[name][0], SEARCH_BOUNDS[name][1], name=name)
        for name in active_params
    ]

    def objective(values: list[float]) -> float:
        all_values = dict(fixed)
        all_values.update(dict(zip(active_params, values)))
        return run_objective(all_values)

    result = forest_minimize(
        func=objective,
        dimensions=search_space,
        n_calls=160,
        n_random_starts=20,
        random_state=42,
        verbose=True,
    )

    optimized = dict(fixed)
    optimized.update(dict(zip(active_params, result.x)))
    return optimized, result
```

**Total budget: 200 calls = 40 (sweep) + 160 (optimize). At ~36s per run, total ~2 hours.**

### 4.2 Correlation Analysis

Before optimization, run a correlation pre-check on the 40 sensitivity samples. For any pair of coefficients with Pearson |r| > 0.8 in their effect on the objective, fix one of the pair at its default value to avoid confounding:

```python
def check_correlations(samples: list[dict], objectives: list[float],
                       active_params: list[str]) -> list[str]:
    """Remove one from each highly correlated pair."""
    from itertools import combinations
    effects = {}
    for name in active_params:
        vals = [s[name] for s in samples]
        r, _ = pearsonr(vals, objectives)
        effects[name] = abs(r)

    to_remove = set()
    for a, b in combinations(active_params, 2):
        vals_a = [s[a] for s in samples]
        vals_b = [s[b] for s in samples]
        r, _ = pearsonr(vals_a, vals_b)
        if abs(r) > 0.8:
            # Remove the one with lower individual effect
            weaker = a if effects[a] < effects[b] else b
            to_remove.add(weaker)
            log(f"Correlated pair: {a} / {b} (r={r:.2f}). Fixing {weaker} at default.")

    return [p for p in active_params if p not in to_remove]
```

### 4.3 Objective Function

```python
def run_objective(coefficient_values: dict[str, float]) -> float:
    """One simulation run. Returns weighted drift score (lower = better)."""
    coefficients = Coefficients(**coefficient_values)

    world = World.from_scenario(
        replay_scenario_path,
        coefficients=coefficients,
    )
    world.quiet = True

    # Stage 1: Run to mid-point, extract state for comparison
    world.run_to(MID_POINT_TICK)  # tick 730 = Jan 1, 2022
    mid_drift = compute_drift(world, mid_targets)

    # Stage 2: Continue to endpoint
    world.run_to(END_TICK)  # tick 1826 = Jan 1, 2025
    end_drift = compute_drift(world, end_targets)

    # Equal weight for mid-point and endpoint
    total_drift = 0.5 * mid_drift + 0.5 * end_drift

    # Per-nation hard constraint: any G20 nation >30% GDP drift adds penalty
    penalty = compute_g20_penalty(world, end_targets)
    total_drift += penalty

    return total_drift
```

### 4.4 The `run_to` Method

Add to `World`:

```python
def run_to(self, tick: float) -> None:
    """Advance simulation to the given tick, then pause."""
    if not self._heartbeats_scheduled:
        self._schedule_heartbeats()
        self._heartbeats_scheduled = True
    self.clock.advance_to(tick)
```

This reuses the existing `clock.advance_to` mechanism. The clock is already incremental -- calling `advance_to(730)` then `advance_to(1826)` processes ticks 0-730, then 731-1826.

### 4.5 Weighted Drift Scoring

```python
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

# G20 nations for the penalty constraint
G20_NATIONS = {
    "usa", "china", "japan", "germany", "uk", "france", "india", "italy",
    "brazil", "canada", "south_korea", "russia", "australia", "mexico",
    "indonesia", "saudi_arabia", "turkey", "argentina", "south_africa",
}


def get_field(world: World, nation_name: str, field: str) -> float:
    """Extract a simulated field value for a nation."""
    eid = world.registry.id_of(nation_name)
    FIELD_MAP = {
        "gdp":             (Economy, "gdp"),
        "inflation":       (Economy, "inflation"),
        "unemployment":    (Economy, "unemployment"),
        "trade_balance":   (Economy, "trade_balance"),
        "stability_index": (Social, "stability_index"),
        "unrest_level":    (Social, "unrest_level"),
        "interest_rate":   (Finance, "interest_rate"),
        "population":      (Demographics, "population"),
    }
    comp_type, attr = FIELD_MAP[field]
    comp = world.state.get_component(eid, comp_type)
    if comp is None:
        return 0.0
    return getattr(comp, attr)


def nation_weight(nation_name: str, gdp_table: dict[str, float]) -> float:
    """Weight = sqrt(GDP) normalized. G20 gets ~80% of total weight."""
    raw = {n: gdp_table.get(n, 1e9) ** 0.5 for n in gdp_table}
    total = sum(raw.values())
    if total == 0:
        return 1.0 / len(gdp_table)
    return raw.get(nation_name, 1e9 ** 0.5) / total


def compute_drift(world: World, targets: dict) -> float:
    """GDP-weighted base drift score."""
    total_drift = 0.0
    for nation, fields in targets.items():
        for field, actual in fields.items():
            simulated = get_field(world, nation, field)
            if abs(actual) < 1e-10:
                continue
            drift = abs(simulated - actual) / abs(actual)
            weight = FIELD_WEIGHTS.get(field, 1.0) * nation_weight(nation, gdp_table)
            total_drift += drift * weight
    return total_drift


def compute_g20_penalty(world: World, targets: dict) -> float:
    """Hard constraint: any G20 nation >30% GDP drift adds +10.0 penalty."""
    penalty = 0.0
    for nation in G20_NATIONS:
        if nation not in targets or "gdp" not in targets[nation]:
            continue
        actual_gdp = targets[nation]["gdp"]
        sim_gdp = get_field(world, nation, "gdp")
        if abs(actual_gdp) < 1e-10:
            continue
        gdp_drift = abs(sim_gdp - actual_gdp) / abs(actual_gdp)
        if gdp_drift > 0.30:
            penalty += 10.0
            log(f"G20 PENALTY: {nation} GDP drift {gdp_drift:.1%} > 30%")
    return penalty
```

### 4.6 Per-Nation Drift Monitoring

Every optimization iteration logs per-nation drift for all nations:

```python
def log_iteration(iteration: int, coefficient_values: dict, world: World,
                  targets: dict, objective: float) -> dict:
    """Log one iteration to JSONL. Returns per-nation drift dict."""
    per_nation = {}
    for nation in targets:
        nation_drift = {}
        for field, actual in targets[nation].items():
            sim = get_field(world, nation, field)
            if abs(actual) > 1e-10:
                nation_drift[field] = abs(sim - actual) / abs(actual)
        per_nation[nation] = nation_drift

    record = {
        "iteration": iteration,
        "objective": objective,
        "coefficients": coefficient_values,
        "per_nation_drift": per_nation,
        "timestamp": datetime.utcnow().isoformat(),
    }

    with open("calibration/runs.jsonl", "a") as f:
        f.write(json.dumps(record) + "\n")

    return per_nation
```

### 4.7 Confidence Extraction

After optimization converges, estimate per-coefficient sensitivity at the optimum by perturbing each coefficient +/-10% individually and measuring the objective change. This is a cheap 1D sensitivity analysis (2 extra calls per active coefficient = ~20 calls total):

```python
def extract_confidence(optimized: dict[str, float], active_params: list[str]) -> dict:
    """Per-coefficient sensitivity at the optimum."""
    baseline_obj = run_objective(optimized)
    confidence = {}

    for name in active_params:
        val = optimized[name]
        lo, hi = SEARCH_BOUNDS[name]

        perturbed_up = dict(optimized)
        perturbed_up[name] = min(val * 1.10, hi)
        obj_up = run_objective(perturbed_up)

        perturbed_down = dict(optimized)
        perturbed_down[name] = max(val * 0.90, lo)
        obj_down = run_objective(perturbed_down)

        sensitivity = max(abs(obj_up - baseline_obj), abs(obj_down - baseline_obj))
        confidence[name] = {
            "optimized_value": val,
            "sensitivity": sensitivity,
            "classification": (
                "tight" if sensitivity > 0.5 else
                "moderate" if sensitivity > 0.1 else
                "loose"
            ),
        }

    # Fixed coefficients get "fixed" classification
    for name in SEARCH_BOUNDS:
        if name not in active_params:
            confidence[name] = {
                "optimized_value": optimized[name],
                "sensitivity": 0.0,
                "classification": "fixed_at_default",
            }

    return confidence
```

### 4.8 Structural Gap Detection

After optimization converges, run the final best configuration and record quarterly snapshots (every 90 ticks) to detect WHEN divergence occurs:

```python
def detect_structural_gaps(optimized: dict[str, float], targets: dict,
                           quarterly_actuals: dict) -> list[dict]:
    """Find nations/fields where the model cannot explain reality."""
    coefficients = Coefficients(**optimized)
    world = World.from_scenario(replay_scenario_path, coefficients=coefficients)
    world.quiet = True

    # Record quarterly snapshots
    quarterly_snapshots = {}
    for quarter_tick in range(90, END_TICK + 1, 90):
        world.run_to(quarter_tick)
        quarterly_snapshots[quarter_tick] = extract_all_fields(world)

    gaps = []
    per_nation = compute_per_nation_drift(world, targets)

    for nation, drift in per_nation.items():
        if drift > 0.20:  # >20% despite optimization
            # Find WHEN: compare quarterly snapshots against interpolated actuals
            divergence_tick = None
            for qt in sorted(quarterly_snapshots.keys()):
                sim_gdp = quarterly_snapshots[qt].get(nation, {}).get("gdp", 0)
                actual_gdp = interpolate_actual(quarterly_actuals, nation, "gdp", qt)
                if actual_gdp > 0 and abs(sim_gdp - actual_gdp) / actual_gdp > 0.15:
                    divergence_tick = qt
                    break

            # Find WHICH field diverges most
            field_drifts = {}
            for field, actual in targets.get(nation, {}).items():
                sim = get_field(world, nation, field)
                if abs(actual) > 1e-10:
                    field_drifts[field] = abs(sim - actual) / abs(actual)
            worst_field = max(field_drifts, key=field_drifts.get) if field_drifts else "unknown"

            gaps.append({
                "nation": nation,
                "field": worst_field,
                "drift": drift,
                "divergence_tick": divergence_tick,
                "divergence_quarter": (
                    f"Q{(divergence_tick // 90) % 4 + 1} {2020 + divergence_tick // 365}"
                    if divergence_tick else "unknown"
                ),
                "diagnosis": (
                    f"{nation} {worst_field} diverges at tick {divergence_tick}. "
                    f"Current equations cannot explain {drift:.0%} drift. "
                    f"Likely needs new event handler or equation."
                ),
            })

    return gaps
```

The `quarterly_actuals` dict contains interpolated real-world data at 90-tick intervals. For years where only annual data is available, linear interpolation between annual values is used.

## 5. Event Database Loader

### 5.1 Recursive YAML Loading

The loader returns raw dicts with string names. The `World` converts them to `SimEvent` objects using the entity registry (the existing `_schedule_events` pattern).

```python
from datetime import date, timedelta
import os
import yaml


def load_event_timeline(
    events_dir: str,
    start_date: str,    # "2020-01-01"
    end_date: str,      # "2025-12-31"
) -> list[dict]:
    """Recursively load all YAML files, filter by date range.

    Returns raw dicts with string entity names (not SimEvent).
    The World converts to SimEvent using entity registry.
    """
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    start_tick = 0
    end_tick = (end - start).days

    all_events = []
    yaml_files = sorted(_recursive_glob(events_dir, "*.yaml"))

    for yaml_file in yaml_files:
        with open(yaml_file) as f:
            data = yaml.safe_load(f)
        if data is None:
            continue
        events_list = data.get("events", data if isinstance(data, list) else [])
        for event_def in events_list:
            tick = _resolve_tick(event_def, start)
            if tick is None or not (start_tick <= tick <= end_tick):
                continue
            event_def["tick"] = tick  # Normalize to tick
            all_events.append(event_def)

    # Sort by tick, then by file order (stable sort preserves insertion order)
    all_events.sort(key=lambda e: e["tick"])
    return all_events


def _resolve_tick(event_def: dict, start_date: date) -> int | None:
    """Convert date or raw tick to tick offset from start_date."""
    if "date" in event_def:
        event_date = date.fromisoformat(event_def["date"])
        return (event_date - start_date).days
    if "tick" in event_def:
        return int(event_def["tick"])
    return None


def _recursive_glob(directory: str, pattern: str) -> list[str]:
    """Recursively find all files matching pattern."""
    import glob
    return glob.glob(os.path.join(directory, "**", pattern), recursive=True)
```

### 5.2 World Integration

The `World` class converts raw event dicts to `SimEvent` using the entity registry. This follows the existing `_schedule_events` pattern:

```python
def _schedule_replay_events(self, raw_events: list[dict]) -> None:
    """Schedule events from the replay event loader."""
    for event_def in raw_events:
        source_name = event_def.get("source", "")
        target_name = event_def.get("target")

        # Resolve through alias table
        source_name = NAME_ALIASES.get(source_name, source_name)
        if target_name:
            target_name = NAME_ALIASES.get(target_name, target_name)

        source_id = self.registry.id_of(source_name)
        target_id = self.registry.id_of(target_name) if target_name else None
        tick = float(event_def["tick"])

        event = SimEvent(
            time=tick, priority=1,
            event_type=event_def["type"],
            source=source_id, target=target_id,
            payload=event_def.get("payload", {}),
            caused_by=[],
        )
        self.clock.schedule(
            tick, priority=1,
            callback=lambda t, e=event: self._handle_scheduled_event(e),
        )
```

### 5.3 New Event Handlers

Each new event type uses a dispatch-table pattern rather than growing if/elif chains. This is the standard pattern for all domains going forward:

```python
class EconomicsDomain:
    # Dispatch table: event_type -> handler method
    _EVENT_HANDLERS = {
        "sanction_imposed": "_handle_sanction",
        "currency_crisis": "_handle_currency_crisis",
        "energy_crisis": "_handle_energy_crisis",
        "natural_disaster": "_handle_natural_disaster",
        "pandemic": "_handle_pandemic",
        "trade_war": "_handle_trade_war",
        "financial_crisis": "_handle_financial_crisis",
        "infrastructure_investment": "_handle_infrastructure_investment",
    }

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        handler_name = self._EVENT_HANDLERS.get(event.event_type)
        if handler_name is None:
            return []
        handler = getattr(self, handler_name)
        return handler(event, world)

    def _handle_pandemic(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes = []
        econ = world.get_component(event.source, Economy)
        if econ is not None:
            shock = event.payload.get("gdp_shock", -0.05)
            old_gdp = econ.gdp
            econ.gdp *= (1 + shock)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Economy",
                field="gdp", old_value=old_gdp, new_value=econ.gdp,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes
```

The same dispatch-table pattern applies to all domains (Social, Military, Geopolitics, etc.).

## 6. 2020 Snapshot Generation

### 6.1 Parameterize `generate_world_data.py`

The existing `scripts/generate_world_data.py` is parameterized to accept a target year. The World Bank API accepts a year parameter natively (the script already uses `fetch_indicator(indicator, year=2023)` -- just change the default).

```bash
# Generate 2020 snapshot
python scripts/generate_world_data.py --year 2020 --output data/snapshots/world_2020

# Generate 2022 mid-point snapshot
python scripts/generate_world_data.py --year 2022 --output data/snapshots/world_2022

# Generate 2025 endpoint snapshot
python scripts/generate_world_data.py --year 2025 --output data/snapshots/world_2025
```

Changes to the script:

```python
import argparse

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2023,
                        help="Target data year")
    parser.add_argument("--output", type=str, default=None,
                        help="Output directory (default: data/world_{year})")
    args = parser.parse_args()

    global OUTPUT_DIR
    OUTPUT_DIR = args.output or f"data/world_{args.year}"
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Pass year to all fetch_indicator calls
    countries = get_countries()
    generate_nations_csv(countries, year=args.year)
    generate_trade_csv(countries, year=args.year)
    # ... etc
```

### 6.2 Missing Nations in 2020

Some nations may lack 2020 data (new states, data gaps, etc.). Handling:

- The script already has fallback years: `[year, year-1, year-2, year-3]`
- Nations with no data for any fallback year are excluded from the snapshot
- Excluded nations are logged: `WARNING: Excluding 'south_sudan' from 2020 snapshot (no GDP data for 2017-2020)`
- These nations are also excluded from the calibration targets and drift calculations
- The list of excluded nations is saved to `data/snapshots/world_2020/excluded.txt`

### 6.3 Data Quality Validation

After generating a snapshot, run a plausibility check comparing against adjacent years:

```python
def validate_snapshot(year: int, output_dir: str) -> list[str]:
    """Compare generated data against year-1 and year+1 for plausibility."""
    warnings = []
    current = load_snapshot(output_dir)

    for adj_year in [year - 1, year + 1]:
        adj_dir = f"data/snapshots/world_{adj_year}"
        if not os.path.exists(adj_dir):
            continue
        adjacent = load_snapshot(adj_dir)

        for nation in current:
            if nation not in adjacent:
                continue
            for field in ["gdp", "population"]:
                cur_val = current[nation].get(field, 0)
                adj_val = adjacent[nation].get(field, 0)
                if adj_val > 0:
                    pct_change = abs(cur_val - adj_val) / adj_val
                    if pct_change > 0.30:
                        warnings.append(
                            f"{nation}.{field}: {year}={cur_val:.2e} vs "
                            f"{adj_year}={adj_val:.2e} ({pct_change:.0%} change)"
                        )

    if warnings:
        log(f"Data quality warnings for {year} snapshot:")
        for w in warnings:
            log(f"  {w}")
    return warnings
```

## 7. Simulation Performance

### 7.1 Benchmark First

Before starting calibration, benchmark the simulation to establish actual runtime:

```bash
python -m aisim benchmark \
  --start data/snapshots/world_2020 \
  --events events/ \
  --ticks 1826 \
  --runs 3
```

Output: average wall-clock time per run, broken down by domain. If a single run exceeds 60 seconds, the `--fast` mode is required for calibration.

### 7.2 Fast Mode

For calibration iterations, a `--fast` mode reduces heartbeat frequency:

```python
# Normal mode: economics heartbeat daily (1826 heartbeats for 5-year run)
# Fast mode: economics heartbeat monthly (60 heartbeats for 5-year run)

def _schedule_heartbeats_fast(self) -> None:
    """Monthly economics heartbeat for calibration. ~30x fewer ticks."""
    duration = self.scenario.duration_ticks
    for month in range(30, duration + 1, 30):
        self.clock.schedule(
            float(month), priority=2,
            callback=lambda t, d=month: self._handle_heartbeat(
                self.economics, t, dt=30.0),
        )
    # Other domains keep their normal schedule (already monthly or less frequent)
    # ... (same as current schedule for non-economics domains)
```

This reduces economics ticks from 1826 to ~60, which is the dominant cost. Other domains are already monthly or less frequent.

Runtime targets:
- Normal mode (daily economics): estimated 2-5 minutes per 5-year run
- Fast mode (monthly economics): target 30-60 seconds per 5-year run
- If fast mode is >60s, further reduce to quarterly economics heartbeat during calibration

## 8. CLI Commands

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
  --mid-target data/snapshots/world_2022 \
  --max-iterations 200 \
  --output calibration/ \
  --fast                                # monthly economics heartbeat

# Forward projection with calibrated coefficients
python -m aisim run scenarios/sanctions_cascade.yaml \
  --coefficients calibration/coefficients.yaml

# Benchmark simulation speed
python -m aisim benchmark \
  --start data/snapshots/world_2020 \
  --events events/ \
  --ticks 1826 \
  --runs 3

# Generate historical snapshot
python scripts/generate_world_data.py --year 2020 --output data/snapshots/world_2020
```

## 9. Dashboard Integration

- New "Calibration" section:
  - Coefficient sensitivity heatmap (green = tight bounds, red = loose, gray = fixed at default)
  - Per-nation drift scores after calibration
  - G20 penalty tracker (which nations triggered the >30% penalty)
  - Structural gap list with diagnoses and divergence quarters
- Scenario runs auto-load calibrated coefficients when available
- Toggle: "Calibrated" vs "Default" coefficients for comparison
- Historical replay visualization: simulated vs actual trajectories overlaid
- Quarterly snapshot comparison chart: sim vs interpolated actuals at 90-tick intervals

## 10. Testing Strategy

### 10.1 Synthetic Calibration Test

Verify the optimizer can recover known coefficients from synthetic data:

```python
def test_synthetic_calibration():
    """Run simulator with known coefficients, use output as target, verify recovery."""
    # 1. Pick known "true" coefficients (perturb 5 defaults by 20%)
    true_coefficients = Coefficients()
    true_coefficients.military_gdp_drag = 0.0024   # +20%
    true_coefficients.tech_gdp_boost = 0.18         # +20%
    true_coefficients.unrest_gdp_drag = 0.024       # +20%
    true_coefficients.taylor_smoothing = 0.93       # altered
    true_coefficients.population_gdp_boost = 0.6    # +20%

    # 2. Run simulator with true coefficients to generate "actual" data
    world = World.from_scenario(test_scenario, coefficients=true_coefficients)
    world.quiet = True
    world.run()
    synthetic_targets = extract_targets(world)

    # 3. Run optimizer starting from defaults
    result = run_calibration(targets=synthetic_targets, max_iterations=100)

    # 4. Verify: recovered coefficients within 15% of true values
    for name in ["military_gdp_drag", "tech_gdp_boost", "unrest_gdp_drag",
                 "taylor_smoothing", "population_gdp_boost"]:
        true_val = getattr(true_coefficients, name)
        recovered_val = result[name]
        assert abs(recovered_val - true_val) / abs(true_val) < 0.15, \
            f"{name}: true={true_val}, recovered={recovered_val}"
```

### 10.2 Event Loader Tests

```python
def test_date_to_tick_conversion():
    """Verify date strings convert to correct tick offsets."""
    events = load_event_timeline("test_events/", "2020-01-01", "2025-12-31")
    # Feb 24, 2022 = day 785 from Jan 1, 2020
    invasion = [e for e in events if e["type"] == "war_declared"][0]
    assert invasion["tick"] == 785

def test_fallback_raw_tick():
    """Verify raw tick integers still work as fallback."""
    events = load_event_timeline("test_events_raw/", "2020-01-01", "2025-12-31")
    assert events[0]["tick"] == 100

def test_entity_name_validation():
    """Verify unresolved names raise ValueError before simulation."""
    with pytest.raises(ValueError, match="Unresolved entity names"):
        load_and_validate("test_events_bad_names/", registry)

def test_alias_resolution():
    """Verify aliases resolve to canonical names."""
    events = load_event_timeline("test_events_aliases/", "2020-01-01", "2025-12-31")
    # "united_states" should resolve
    assert events[0]["source"] == "united_states"  # raw, alias resolved at World level

def test_same_tick_ordering():
    """Verify same-tick events maintain file order."""
    events = load_event_timeline("test_events_same_tick/", "2020-01-01", "2025-12-31")
    same_tick = [e for e in events if e["tick"] == 100]
    assert len(same_tick) == 2
    assert same_tick[0]["source"] == "usa"   # alphabetically first file
    assert same_tick[1]["source"] == "uk"    # alphabetically second file
```

### 10.3 Coefficient Propagation Test

```python
def test_coefficients_reach_domains():
    """Verify coefficient values propagate to domain calculations."""
    coeff = Coefficients(military_gdp_drag=0.010)  # 5x default
    world = World.from_scenario(test_scenario, coefficients=coeff)
    world.quiet = True

    # Run 1 tick to trigger economics heartbeat
    world.run_to(1.0)

    # GDP drag from military spending should be ~5x larger than with defaults
    # (exact comparison depends on military spending ratio, but direction is clear)
    nation_gdp_after = get_field(world, "usa", "gdp")

    world_default = World.from_scenario(test_scenario)
    world_default.quiet = True
    world_default.run_to(1.0)
    nation_gdp_default = get_field(world_default, "usa", "gdp")

    # With 5x military drag, GDP should be lower
    assert nation_gdp_after < nation_gdp_default
```

### 10.4 Smoke Test

```python
def test_full_replay_smoke():
    """End-to-end: load 2020, replay events, verify no crashes, check drift < 100%."""
    world = World.from_scenario(replay_scenario)
    world.quiet = True
    world.run()

    # Verify: no NaN, no negative GDP, no infinite values
    for nation in world.nation_names:
        gdp = get_field(world, nation, "gdp")
        assert not math.isnan(gdp), f"{nation} GDP is NaN"
        assert gdp > 0, f"{nation} GDP is non-positive: {gdp}"
        assert gdp < 1e15, f"{nation} GDP implausibly large: {gdp}"

    # Drift should be < 100% (baseline sanity, before calibration)
    drift = compute_drift(world, targets_2025)
    assert drift < 50.0, f"Uncalibrated drift {drift} is implausibly high"
```

## 11. Implementation Order

| Step | What | Depends On | Estimate |
|------|------|-----------|----------|
| 1 | Coefficients dataclass + YAML serialization | Nothing | 1 hour |
| 2 | Wire coefficients into all 11 domains (replace hardcoded values) | Step 1 | 3 hours |
| 3 | Event database loader (recursive YAML, date-to-tick, aliases, validation) | Nothing | 2 hours |
| 4 | New event type handlers (pandemic, coup, financial_crisis, etc.) | Steps 2 AND 3 | 4 hours |
| 5 | Historical 2020 snapshot (parameterize generate_world_data.py) | Nothing | 1 hour |
| 6 | Curated event timeline 2020-2026 (~50-100 events) | Step 3 | 4 hours |
| 7 | `run_to` method + fast mode heartbeats | Nothing | 1 hour |
| 8 | Replay CLI command + benchmark | Steps 2, 3, 5, 6, 7 | 2 hours |
| 9 | Bayesian optimizer + calibration loop (two-stage) | Steps 2, 8 | 4 hours |
| 10 | Structural gap detection (quarterly snapshots) | Step 9 | 2 hours |
| 11 | Tests (synthetic calibration, loader, propagation, smoke) | Steps 2, 3, 9 | 3 hours |
| 12 | Dashboard calibration tab | Step 9 | 3 hours |

Steps 1, 3, 5, 7 can run in parallel. Steps 2, 4, 6 can run in parallel after their dependencies.

## 12. Dependencies

- `scikit-optimize` (skopt) -- Bayesian optimization. `pip install scikit-optimize`. Uses `forest_minimize` with random forest surrogate.
- `scipy` -- Already installed. Used for `spearmanr` correlation in sensitivity sweep.
- `wbgapi` -- Already installed. World Bank API for historical snapshots. Accepts year parameter natively.
- `pyyaml` -- Already installed. Event file parsing.

No DuckDB dependency for calibration. Run history is stored as JSONL (one JSON object per line), which is simpler, human-readable, and needs no extra dependencies.

## 13. Constraints

- Runs on laptop. 200 iterations x ~36s (fast mode) = ~2 hours for calibration.
- No paid API calls. All data from World Bank API (free) + curated events.
- Calibration results persist to disk. Run once, use forever (until model changes).
- G20 hard constraint: any G20 nation >30% GDP drift adds +10.0 penalty to objective function, ensuring large economies are well-calibrated even when GDP-weighting alone might suppress their signal.
