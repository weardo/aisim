# AISim — World Scenario Explorer

**Design Spec v1.0 — 2026-03-29**

## 1. Vision & Framing

**What it is:** A computational engine that models real-world entities (nations, corporations, markets, militaries, institutions) and their interdependencies, then runs forward simulations to explore how events cascade across domains.

**What it is NOT:**

- Not a predictor. It explores scenario spaces and identifies robust patterns.
- Not a game. No graphics, no animation. Pure computation with a data dashboard (later).
- Not an LLM wrapper. The engine runs on math, rules, and equations. LLMs are optional, offline tools.

**Core output:** For any scenario, the system produces:

1. A range of outcomes (not a single prediction) with confidence bands
2. A causal provenance graph explaining WHY each outcome happened — which upstream event caused which downstream effect
3. Sensitivity analysis — which parameters matter most, where is the model uncertain

The product is the reasoning, not the prediction.

**Incremental philosophy:** Each version is a fully working simulator. V1 has 5 nations and 2 domains. V10 has 200 nations and 12 domains. Same engine, same architecture, more data and rules.

**Constraints:**

- Runs on a personal laptop (16-32GB RAM, consumer CPU/GPU)
- Zero cost in the simulation loop — no paid API calls during simulation
- Local-first, all dependencies pip-installable
- Single process, no distributed infrastructure required

---

## 2. Architecture Overview

Seven components, layered bottom-up:

```
┌─────────────────────────────────────────────────────┐
│  7. Dashboard (later)          — see what's happening│
│  6. Scenario Interface         — ask "what if?"      │
│  5. Analysis & Calibration     — sensitivity, drift  │
│  4. Cognition (rule-based)     — how entities decide │
│  3. Propagation Engine         — how changes cascade │
│  2. World State                — what exists          │
│  1. Core Engine                — time, events, tick   │
└─────────────────────────────────────────────────────┘
```

Each layer depends only on the layer below it. You can run layers 1-4 and have a working simulator. Layer 5 makes it smarter. Layer 6 makes it interactive. Layer 7 makes it visible.

Three core data structures that everything flows through:

```
Entity Store ←──→ Dependency Graph ←──→ Event Bus
(what exists)     (how things connect)   (what happens)
```

- **Entity Store:** All world entities as ECS components with Pydantic typed shells
- **Dependency Graph:** Continuous structural relationships (trade flows, alliances, resource chains). NetworkX directed graph.
- **Event Bus:** Discrete happenings (war declared, sanction imposed, election result). Simple priority queue.

**Key principle:** Domains are lenses, not silos. There is ONE unified world state. An economics "domain" is a perspective that reads any component but only writes to economic components. A geopolitics domain reads economic data freely (because sanctions affect trade) but only writes to diplomatic/political components. No artificial boundaries between domains.

---

## 3. Technology Stack

### Off-the-shelf (60%)

| Concern | Library | Role |
|---------|---------|------|
| Event clock/scheduler | SimPy | Deterministic heap-queue scheduler, used as pure clock without process model |
| Entity-Component System | esper | Entity lifecycle, component storage, processor ordering |
| Dependency graph | NetworkX (→ rustworkx when needed) | Directed weighted graph for structural dependencies |
| State machines | transitions | Hierarchical entity state transitions with callbacks |
| Entity schemas | Pydantic | Typed shells on ECS, validation, serialization |
| ODE integration | scipy.integrate | Stock-flow continuous dynamics (solve_ivp) |
| Immutable state | pyrsistent | Copy-on-write state trees for branching and history |
| Analytical queries | DuckDB | Time-travel queries over Parquet-stored provenance |
| Provenance storage | Parquet (via pyarrow) | Append-only columnar storage for state change history |
| Data: economics | wbgapi, fredapi | World Bank indicators, FRED economic time series |
| Data: conflicts | ACLED (future) | Political violence and protest events |
| Data: global events | GDELT (future) | Global event stream, 15-min updates |
| LLM access (optional) | Ollama + LiteLLM + Instructor | Local models only, structured output, zero cost |

### Custom-built (40%)

| Concern | Why Custom |
|---------|-----------|
| Tick processor | Hybrid discrete+continuous propagation — nothing off-the-shelf does this |
| Volatility tracker | Novel adaptive-resolution concept |
| Domain plugin interface | Protocol for composable domain lenses |
| Provenance system | Causal chain tracking integrated with state changes |
| Calibration system | Dual-track drift detection and confidence scoring |
| Anomaly detection | Oscillation, outlier, and bound-violation monitors |
| Scenario engine | YAML loading, branching, Monte Carlo forking |
| CLI | Scenario runner, tracer, calibration tools |

---

## 4. Core Engine (Layer 1)

### Time Model

Event-driven with domain heartbeats. SimPy Environment as the clock. Time unit: 1.0 = 1 day (configurable).

Clock advances to next scheduled event, not fixed ticks. Quiet periods are skipped. Crises get fine-grained resolution.

Each domain registers heartbeat events:

- Economics: daily (1.0)
- Geopolitics: weekly (7.0)
- Military: daily when active, weekly when idle
- Demographics: monthly (30.0)
- Climate: seasonal (90.0)

### Tick Processing

A "tick" fires whenever the clock reaches a scheduled event. Within each tick:

**Phase 1 — DISCRETE:** Event fires → event bus notifies subscribers → subscribers generate state change proposals → proposals validated against sanity bounds → committed to world state.

**Phase 2 — CONTINUOUS:** Affected entities identified via dependency graph → stock-flow ODEs re-solved for affected subsystems (scipy.integrate.solve_ivp over the time delta since last solve) → continuous state updated.

**Phase 3 — RESOLUTION:** Check for threshold crossings → generate NEW events for future ticks → update volatility scores → record provenance.

**Anti-cascade rule:** Discrete events generate future events, never same-tick events. A sanction at T=10 affects economics via ODE over [10, 11]. If GDP crosses a crisis threshold at T=11, a political_crisis event fires at T=11 — a new tick. No infinite cascades within a tick. The time delay IS the dampening.

---

## 5. World State (Layer 2)

### Entity-Component System

Entities are integer IDs with component bags (esper). Pydantic models provide typed access.

Core components:

```python
@dataclass
class Economy:
    gdp: float
    inflation: float
    unemployment: float
    trade_balance: float
    debt_to_gdp: float

@dataclass
class Military:
    strength: float           # 0.0 - 1.0 normalized
    readiness: float          # 0.0 - 1.0
    active_conflicts: int
    nuclear_capable: bool

@dataclass
class Diplomacy:
    alliances: list[int]
    rivals: list[int]
    sanctions_imposed: list[int]
    sanctions_received: list[int]
    diplomatic_tension: dict[int, float]

@dataclass
class Demographics:
    population: float
    growth_rate: float
    median_age: float
    urbanization: float

@dataclass
class Territory:
    region: str
    resources: dict[str, float]
    strategic_value: float

@dataclass
class Stability:
    overall: float             # 0.0 - 1.0, derived from economic + political + social factors
    economic: float            # 0.0 - 1.0
    political: float           # 0.0 - 1.0
    social: float              # 0.0 - 1.0

@dataclass
class BehaviorProfile:
    aggression: float          # 0.0 - 1.0
    risk_tolerance: float      # 0.0 - 1.0
    cooperation_bias: float    # 0.0 - 1.0
    economic_priority: float   # vs military (sums to 1.0)
```

### Relationship Entities

Trade agreements, alliances, and other multi-party relationships are first-class entities:

```python
@dataclass
class TradeRelationship:
    parties: list[int]
    volume: float
    tariff_rate: float
    dependency_score: float

@dataclass
class Alliance:
    members: list[int]
    type: str                  # "military", "economic", "political"
    strength: float
    binding: bool
```

### Sanity Bounds

Every numeric field has min/max bounds. Updates that violate bounds are clamped and flagged as anomalies.

```python
BOUNDS = {
    'Economy.gdp': (0, 200e12),
    'Economy.inflation': (-0.5, 10.0),
    'Military.strength': (0.0, 1.0),
    'Stability.*': (0.0, 1.0),
    'Diplomacy.diplomatic_tension.*': (0.0, 1.0),
}
```

### State Management

pyrsistent immutable trees with structural sharing.

- Every tick produces a new immutable state root
- Branching = keeping a reference (O(1) cost)
- History = list of immutable snapshots (last 100 ticks in memory)
- Time travel = index into the history list
- Diff = structural comparison of two snapshots
- Periodic export to DuckDB/Parquet for long-range analytical queries

---

## 6. Propagation Engine (Layer 3)

### Dependency Graph

NetworkX directed weighted graph. Nodes = entity IDs. Edges = structural dependencies.

```python
graph.add_edge("usa", "china",
    type="trade_dependency",
    weight=0.15,
    component_read="Economy.trade_balance",
    component_write="Economy.gdp",
    transfer_function="linear_dampened"
)
```

Transfer functions define how one entity's state affects another:

```python
TRANSFER_FUNCTIONS = {
    "linear_dampened":  lambda delta, weight, dt: delta * weight * (1 - exp(-dt)),
    "threshold":        lambda delta, weight, dt: delta * weight if abs(delta) > 0.1 else 0,
    "proportional":     lambda delta, weight, dt: delta * weight * dt,
}
```

Domain experts tune transfer functions without touching engine code. Swapping a simple transfer function for a sophisticated one instantly increases that region's realism.

### Event Bus

SimPy-backed priority queue.

```python
@dataclass
class SimEvent:
    time: float
    priority: int              # 0=urgent, 1=normal, 2=low
    type: str
    source: int
    target: int | None
    payload: dict
    caused_by: list[str]       # provenance chain
```

Entities subscribe to event types via their domain's event_subscriptions.

### Volatility Tracking

```python
@dataclass
class VolatilityScore:
    entity_id: int
    score: float               # 0.0 = dormant, 1.0 = maximum turbulence
    recent_changes: int
    upstream_pressure: float

# score = 0.7 * own_changes_normalized + 0.3 * avg(upstream_volatility)
# Decays by 0.95 per tick when idle
```

Volatility drives: heartbeat frequency, provenance detail level, cognition tier (future), dashboard surfacing.

---

## 7. Cognition — How Entities Decide (Layer 4)

Zero-cost by default. The simulation runs on math, not LLMs.

### Tier 0: Mathematical Models (99% of computation)

- Economic equations: Cobb-Douglas production (Y = A * K^α * L^(1-α)), IS-LM, supply/demand
- Game theory: Nash equilibrium, tit-for-tat, minimax
- Behavioral heuristics: if stability < 0.3 → increase military spending
- Statistical models: regression, Markov chains

### Tier 1: Decision Trees with Weighted Scoring (0.9%)

Codified expert knowledge as branching rules with multi-criteria scoring.

Example — "Should Nation X impose sanctions?":

```
economic_cost   = trade_volume_with_target / gdp    → weight: -0.4
political_gain  = domestic_approval_boost            → weight: +0.3
alliance_pressure = allies_requesting / total_allies → weight: +0.2
escalation_risk = target_military_strength           → weight: -0.1
score = weighted_sum → if score > threshold → impose
```

Thresholds parameterized by BehaviorProfile (hawkish nations have lower thresholds for military action).

### Tier 2: Local LLM via Ollama (OPTIONAL, 0.1%)

- Quantized 3-7B model (Qwen2.5-3B, Llama-3.2-3B) running locally
- Used ONLY for novel situations where no decision tree applies
- Structured output via Instructor + Pydantic
- Response cached — same situation → reuse cached decision
- Can be disabled entirely with zero impact on simulation

### Decision Validation

Every Tier 1+ decision passes through constraint checks before application:

- Can't declare war on an ally without first breaking the alliance
- Can't spend more than available budget
- Can't impose sanctions on self
- Logical consistency checks specific to each action type

### Behavior Profiles

Each entity has numeric traits that parameterize decision trees:

- aggression, risk_tolerance, cooperation_bias, economic_priority
- Initialized from real-world data
- Evolve during simulation based on events (attacked nation becomes more hawkish)

---

## 8. Analysis, Calibration & Observability (Layer 5)

### Causal Provenance

Every state change records its cause chain:

```python
@dataclass
class StateChange:
    tick: float
    entity_id: int
    component: str
    field: str
    old_value: Any
    new_value: Any
    domain: str
    trigger: str               # "event:sanction_imposed" or "ode:trade_flow"
    caused_by: list[str]
    confidence: float
```

Storage: last 100 ticks in memory, older streamed to Parquet, queryable via DuckDB across full history.

Memory budget: ~5,000 entities × ~10 changes/tick × 200 bytes = ~10MB per tick window. ~1GB per 1,000 ticks on disk. Laptop-friendly.

### Calibration (Dual-Track)

Operates outside the simulation loop. Compare simulation output against real-world data:

- Drift score per entity per domain
- Confidence rating: green (<5% drift), yellow (5-20%), red (>20%)
- Identifies which parameters need re-calibration
- No runtime cost — it's a post-run analysis tool

### Anomaly Detection

Three checks per tick (near-zero cost):

1. **Bound violations** — values clamped at sanity bounds
2. **Oscillation detection** — sign-flip counting over last 10 values per field (≥4 flips = oscillating)
3. **Statistical outliers** — single-tick change exceeding 3σ of historical changes

Anomalies are logged and optionally pause the simulation.

### Sensitivity Analysis

On-demand, not per-tick. Perturb one parameter, run N simulations, measure outcome variance:

```python
sensitivity_analysis(scenario, parameter="russia.behavior.aggression", n_runs=20, perturbation=0.1)
# Returns: variance, range, and whether the output is sensitive to this parameter
```

---

## 9. Domain Systems (Layer 2.5)

### Domain Protocol

```python
class Domain(Protocol):
    name: str
    owns: list[type]
    reads: list[type]
    event_subscriptions: dict[str, Callable]
    heartbeat_interval: float

    def update_continuous(self, entities, dt, graph) -> list[StateChange]: ...
    def handle_event(self, event, entities) -> list[StateChange]: ...
    def check_thresholds(self, entities) -> list[SimEvent]: ...
```

Read anything, write only owns. Engine enforces this.

### MVP Domains

**Economics:**
- Owns: Economy, TradeRelationship
- Reads: Military, Diplomacy, Demographics, Territory
- Heartbeat: 1 day
- Models: Cobb-Douglas GDP, basic inflation, unemployment, trade flows via dependency graph

**Geopolitics:**
- Owns: Diplomacy, BehaviorProfile
- Reads: Economy, Military, Demographics
- Heartbeat: 7 days (daily during crises)
- Models: Diplomatic tension, alliance strength, conflict risk, strategic decision trees

### Future Domains (incremental, one at a time)

| Domain | Key Models | Target Version |
|--------|-----------|----------------|
| Military | Force projection, attrition, logistics | V0.6 |
| Demographics | Population, migration, urbanization | V0.7 |
| Technology | Innovation diffusion, disruption curves | V0.8 |
| Energy/Resources | Supply/demand, depletion, substitution | V0.9 |
| Social/Domestic | Unrest, media cycles, polarization | V1.0 |
| Climate | Emissions, temperature, extreme events | V1.1 |
| Regulatory | Policy diffusion, compliance costs | V1.2 |
| Information/Media | Narrative propagation, disinformation | V1.3 |
| Finance | Interest rates, debt, currency, markets | V1.4 |

### Data Ingestion

**Phase 1 (MVP):** Static CSVs shipped with the project. World Bank + SIPRI data. Hand-coded behavior profiles. Zero API calls, works offline.

**Phase 2:** Semi-automated refresh via wbgapi/fredapi. User-triggered.

**Phase 3:** Continuous GDELT/ACLED ingestion with entity resolution (fuzzy string matching + alias tables, no LLM).

---

## 10. Scenario Interface (Layer 6)

### YAML Scenario Files (canonical format)

```yaml
name: "Russia Sanctions Cascade"
start_date: "2026-01-01"
duration_ticks: 365

overrides:
  russia:
    economy.gdp: 1.9e12
    behavior.aggression: 0.65

events:
  - tick: 30
    type: "sanction_imposed"
    source: "usa"
    target: "russia"
    payload:
      severity: "heavy"
      sectors: ["energy", "finance", "technology"]

outputs:
  - entity: "russia"
    fields: ["economy.gdp", "stability"]
  - entity: "eu"
    fields: ["economy.inflation"]
```

### Python API

```python
from aisim import World, Scenario, run

world = World.from_data("data/world_2026.csv")
scenario = Scenario.load("scenarios/sanctions_cascade.yaml")
result = run(world, scenario, ticks=365)

result.entity("russia").field("economy.gdp").series()
result.provenance("russia", "economy.gdp", tick=100)
result.sensitivity("russia.behavior.aggression", n_runs=20)
```

### CLI

```bash
python -m aisim run scenarios/sanctions_cascade.yaml
python -m aisim run scenarios/sanctions_cascade.yaml --sensitivity russia.behavior.aggression
python -m aisim calibrate --scenario scenarios/sanctions_cascade.yaml --reality data/reality_2026.csv
python -m aisim trace russia economy.gdp --tick 100
python -m aisim fork results/run_001.parquet --from-tick 50 --inject "war_declared:russia:ukraine"
```

---

## 11. Incremental Build Plan

Each version is fully functional and produces real output.

| Version | Scope | Proves |
|---------|-------|--------|
| V0.1 | Core engine: SimPy clock, esper ECS, event bus. 2 hardcoded nations, Economy only. Print to terminal. | Engine ticks, events fire, state changes |
| V0.2 | 5 nations. Economics + Geopolitics domains. Dependency graph + ODE. YAML scenarios. CSV output. | Cross-domain cascade, ODE feedback |
| V0.3 | Provenance tracking. Parquet streaming. DuckDB queries. Anomaly detection. Volatility scoring. CLI. | "Why did this happen?" is answerable |
| V0.4 | Real World Bank/SIPRI data. ~30 nations. Behavior profiles from historical data. Calibration scoring. | Runs on real numbers, not toy data |
| V0.5 | Branching (pyrsistent). Monte Carlo sensitivity. Python API stabilized. Confidence scoring. | Scenario exploration vision works |
| V0.6+ | One new domain per increment. Dashboard project starts in parallel. | Incremental complexity growth |

---

## 12. Key Design Decisions & Rationale

| Decision | Rationale |
|----------|-----------|
| Scenario explorer, not predictor | IARPA research shows even experts barely beat chance. Value is in structured causal reasoning. |
| Zero LLM cost in simulation | Laptop constraint + LLM non-determinism + cost explosion at scale |
| Hybrid propagation (ODE + events) | Victoria 3 proved discrete-only oscillates. Feedback loops need ODE solvers. |
| Domains as lenses, not modules | Real-world domains are deeply entangled. Sanctions are simultaneously geopolitical, economic, legal, social. |
| Future events only, no same-tick cascade | Anti-oscillation guarantee. Time delay = natural dampening. |
| Causal provenance as primary output | Without explainability, predictions are worthless. Provenance IS the product. |
| Immutable state trees (pyrsistent) | O(1) branching, structural sharing, no event replay overhead. Simpler than event sourcing. |
| Sanity bounds + anomaly detection | "Drunk cats" problem — mechanically valid but logically absurd emergent states must be caught. |
| NetworkX first, rustworkx later | Only ~5-20K entities. Profile first, optimize only if needed. |
| Static CSV data for MVP | Zero API cost, works offline, fully functional without internet. |

---

## 13. Risks & Mitigations

| Risk | Likelihood | Mitigation |
|------|-----------|------------|
| Equifinality — model fits history for wrong reasons | High | Sensitivity analysis, multi-run variance, confidence scoring per domain |
| Oscillation in economic models | Medium | ODE solver with dampening, oscillation detection, sanity bounds |
| Degenerate emergent states | Medium | Anomaly detection, decision validation, human review triggers |
| Butterfly effect — sensitivity to initial conditions | High | Never claim single-run predictions. Always present ranges. |
| Scope creep — trying to model everything at once | High | Strict incremental plan. Each version is complete. One domain at a time. |
| Performance at 30+ nations | Low | ~5-20K entities is well within Python/NetworkX capability |
| Data staleness | Medium | Phase 2 adds semi-automated refresh. Phase 3 adds continuous ingestion. |

---

## 14. Project Structure

```
aisim/
├── aisim/
│   ├── __init__.py
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── clock.py           # SimPy-based event scheduler
│   │   ├── ecs.py             # esper wrapper + Pydantic typed shells
│   │   ├── event_bus.py       # Event types, subscriptions, bus
│   │   ├── graph.py           # Dependency graph + transfer functions
│   │   ├── propagation.py     # Tick processor: discrete → continuous → resolution
│   │   ├── state.py           # pyrsistent state management + branching
│   │   └── volatility.py      # Volatility scoring
│   ├── components/
│   │   ├── __init__.py
│   │   ├── economy.py
│   │   ├── military.py
│   │   ├── diplomacy.py
│   │   ├── demographics.py
│   │   ├── territory.py
│   │   ├── behavior.py
│   │   └── relationships.py   # TradeRelationship, Alliance, etc.
│   ├── domains/
│   │   ├── __init__.py
│   │   ├── base.py            # Domain protocol
│   │   ├── economics.py
│   │   └── geopolitics.py
│   ├── cognition/
│   │   ├── __init__.py
│   │   ├── rules.py           # Tier 0: mathematical models
│   │   ├── decisions.py       # Tier 1: decision trees
│   │   ├── validation.py      # Decision validation (secretary agent)
│   │   └── llm.py             # Tier 2: optional Ollama integration
│   ├── analysis/
│   │   ├── __init__.py
│   │   ├── provenance.py      # Causal provenance tracking
│   │   ├── calibration.py     # Dual-track drift detection
│   │   ├── anomaly.py         # Oscillation, outlier, bound detection
│   │   └── sensitivity.py     # Monte Carlo sensitivity analysis
│   ├── data/
│   │   ├── __init__.py
│   │   ├── loader.py          # CSV/YAML data loading
│   │   ├── export.py          # Parquet/DuckDB export
│   │   └── ingestion.py       # Future: GDELT/ACLED/wbgapi
│   ├── scenario.py            # YAML scenario loading + execution
│   ├── world.py               # World initialization + top-level API
│   └── cli.py                 # CLI entry point
├── data/
│   ├── nations.csv            # Initial nation data (World Bank/SIPRI)
│   ├── trade.csv              # Trade relationships
│   ├── alliances.csv          # Alliance data
│   └── profiles.csv           # Behavior profiles
├── scenarios/
│   ├── sanctions_cascade.yaml
│   └── ...
├── tests/
│   └── ...
├── pyproject.toml
└── README.md
```
