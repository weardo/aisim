# Causal Consequence Graph — Design Spec

**Date:** 2026-04-16
**Status:** Approved
**Scope:** Full vision — entities + events as core primitives, Kuzu graph DB, multi-hop consequence engine, temporal event sourcing, evolution loop

## 1. Vision

AISim evolves from a tick-driven simulation into an **event-driven causal reasoning engine**. The entire system reduces to two primitives:

- **Entities** have attributes (GDP, military strength, stability) and relationships to other entities (trade, alliance, rivalry)
- **Events** act on entities — modifying attributes, creating/destroying/mutating relationships, and generating more events

Simulation = running events on entities. World state = entities + relationships after all events. History = the ordered event log. Prediction = "inject event X, trace consequences." The graph DB holds the world model; the consequence engine computes how events reshape it.

### Goals

- Scale to thousands of entities (nations, sub-national actors, corporations, NGOs, shadow entities)
- Inject any event, get layered consequence analysis: immediate/secondary/long-term, major/minor, multi-domain, multi-attribute, with confidence scores and causal chains
- System evolves — learns from GDELT observations, adjusts edge weights and confidence models
- Full temporal history — reconstruct any past state, fork timelines, compare branches
- Dual consumer: the simulation loop uses consequence analysis for propagation, AND the analyst API exposes it as queryable intelligence

### Non-Goals (for this spec)

- GPU or cloud compute — laptop-first remains the constraint
- LLM in the simulation loop — zero LLM cost at runtime
- Real-time sub-second event processing — near-real-time (seconds) is sufficient
- Replacing DuckDB rules engine — rules stay in DuckDB, relationships move to Kuzu

## 2. Architecture Overview

```
┌────────────────────────────────────────────────────────┐
│                     Event Stream                        │
│  (unified priority queue: GDELT, scheduled, cascade,    │
│   threshold, scenario)                                  │
└───────────────────────┬────────────────────────────────┘
                        │
                        ▼
              ┌───────────────────┐
              │ ConsequenceEngine  │
              │                   │
              │ 1. Receive event  │
              │ 2. Cascade        │◀──▶ Kuzu (Cypher traversal)
              │    traversal      │
              │ 3. Per-attribute  │◀──▶ Esper (entity state)
              │    effect calc    │
              │ 4. Classify       │
              │ 5. Write causal   │──▶ Kuzu (AFFECTS, MUTATES, TRIGGERS)
              │    edges          │
              │ 6. Return         │──▶ State changes (apply to Esper)
              │    ConsequenceMap  │──▶ API layer (analyst queries)
              └───────────────────┘
                        │
            ┌───────────┼───────────┐
            ▼           ▼           ▼
        Esper ECS    Kuzu DB     DuckDB
        (entity      (relations   (rules
         state)       + causal     engine)
                      history)
```

### Store Responsibilities

| Store | Owns | Does Not Own |
|-------|------|--------------|
| **Esper ECS** | Entity attributes (GDP, military strength, population, etc.) | Relationships between entities |
| **Kuzu** | Entity identity (nodes), all relationships (structural edges), all causal history (event nodes, causal edges), temporal mutation log | Entity attribute values |
| **DuckDB** | Condition-effect rules, threshold rules, event rules, coefficients | Entity state, relationships |

### Data Flow

```
Entity lifecycle:   Esper (source of truth) ──projection──▶ Kuzu (identity node)
Relationship lifecycle: Kuzu (source of truth, exclusive)
Attribute changes:  ConsequenceEngine ──writes──▶ Esper
Edge mutations:     ConsequenceEngine ──writes──▶ Kuzu
Rule evaluation:    DuckDB ──reads──▶ Esper (attribute values)
```

## 3. Graph Schema

### Node Tables

```
Entity (
    eid           INT64   PRIMARY KEY   -- matches Esper entity ID
    name          STRING                -- "usa", "china", "sinaloa_cartel"
    entity_type   STRING                -- "nation", "corporation", "shadow",
                                        --  "subnational", "ngo"
)

Event (
    event_id      INT64   PRIMARY KEY   -- auto-increment
    event_type    STRING                -- "tariff_imposed", "military_buildup",
                                        --  "gdp_quarterly_report", "monsoon_season"
    tick          FLOAT                 -- simulation time (or real timestamp in living mode)
    severity      STRING                -- "light", "moderate", "heavy"
    source_eid    INT64                 -- who/what initiated
    target_eid    INT64                 -- who was targeted (nullable for global events)
    origin        STRING                -- "scenario", "gdelt", "scheduled", "cascade",
                                        --  "threshold", "hypothetical"
    payload       STRING                -- JSON blob for event-specific data
)
```

### Structural Edge Tables (The Living World)

All structural edges carry temporal properties (`created_tick`, `updated_tick`) and a standardized `weight` field (FLOAT, 0.0-1.0) used as the propagation attenuation factor in cascade queries. For edges where weight is derived from another property (e.g., `ALLIED_WITH.weight` derived from `strength`, `SUPPLIES.weight` derived from `dependency`), the derivation happens at edge creation/mutation time — `weight` is always a concrete stored value, never computed at query time. Dissolved edges are recorded in the mutation log and removed from the active graph.

```
TRADES_WITH       Entity -> Entity
    volume             FLOAT     -- bilateral trade volume (USD)
    tariff_rate        FLOAT     -- tariff percentage
    dependency_score   FLOAT     -- yearly impact fraction
    weight             FLOAT     -- propagation attenuation factor
    transfer_fn        STRING    -- transfer function name (e.g., "linear_dampened")
    sectors            STRING    -- comma-separated: "energy,tech,agriculture"
    created_tick       FLOAT
    updated_tick       FLOAT

ALLIED_WITH       Entity -> Entity
    alliance_type      STRING    -- "military", "economic", "political"
    strength           FLOAT     -- cohesion 0.0-1.0
    binding            BOOL
    weight             FLOAT     -- propagation attenuation (derived from strength)
    created_tick       FLOAT
    updated_tick       FLOAT

RIVALS            Entity -> Entity
    tension            FLOAT     -- 0.0-1.0
    weight             FLOAT     -- propagation attenuation (derived from tension)
    created_tick       FLOAT
    updated_tick       FLOAT

SANCTIONS         Entity -> Entity
    severity           STRING    -- "light", "moderate", "heavy"
    target_sectors     STRING    -- comma-separated
    weight             FLOAT     -- propagation attenuation (derived from severity)
    created_tick       FLOAT
    updated_tick       FLOAT

SUPPLIES          Entity -> Entity
    commodity          STRING    -- "oil", "gas", "semiconductors", "rare_earth"
    volume             FLOAT
    dependency         FLOAT     -- 0.0-1.0
    weight             FLOAT     -- propagation attenuation (derived from dependency)
    created_tick       FLOAT
    updated_tick       FLOAT

CULTURAL_TIES     Entity -> Entity
    affinity           FLOAT     -- 0.0-1.0
    bloc               STRING    -- "western", "confucian", "islamic", etc.
    weight             FLOAT     -- propagation attenuation (derived from affinity)
    created_tick       FLOAT

INFLUENCES        Entity -> Entity
    influence_type     STRING    -- "economic", "military", "political", "media"
    strength           FLOAT     -- 0.0-1.0
    weight             FLOAT     -- propagation attenuation (derived from strength)
    created_tick       FLOAT
    updated_tick       FLOAT

BORDERS           Entity -> Entity
    contested          BOOL
    shared_resources   STRING    -- comma-separated: "water", "oil", "fishing"
    weight             FLOAT     -- propagation attenuation
    created_tick       FLOAT
```

### Causal Edge Tables (The History)

```
AFFECTS           Event -> Entity
    impact             FLOAT     -- magnitude of effect (-1.0 to 1.0)
    component          STRING    -- "Economy", "Military", "Social", etc.
    field              STRING    -- "gdp", "trade_balance", "stability_index"
    horizon            STRING    -- "immediate", "medium", "long"
    confidence         FLOAT     -- 0.0-1.0
    hop_depth          INT16     -- cascade depth where discovered
    path_signature     STRING    -- serialized path:
                                 --   "usa-[TRADES_WITH]->china-[SUPPLIES]->japan"

MUTATES           Event -> Entity
    edge_type          STRING    -- which structural edge was changed
    target_eid         INT64     -- other end of the mutated edge
    field              STRING    -- "volume", "tension", "strength"
    old_value          FLOAT
    new_value          FLOAT

TRIGGERS          Event -> Event
    delay_ticks        FLOAT     -- time lag before triggered event fires
    probability        FLOAT     -- likelihood (0.0-1.0) that trigger fires
    mechanism          STRING    -- "threshold", "cascade", "structural"

CONFIRMED_BY      Event -> Event
    delta              FLOAT     -- abs(predicted - observed) magnitude gap
    accuracy_score     FLOAT     -- 0.0-1.0 how close prediction was
    observed_tick      FLOAT     -- when the confirming observation arrived
```

### What Gets Removed from Current System

| Current | Replaced By |
|---------|-------------|
| `DependencyGraph` class (`engine/graph.py`) | Kuzu structural edges + Cypher queries |
| `TradeRelationship` component + entities in registry | `TRADES_WITH` edges |
| `Alliance` component + entities in registry | `ALLIED_WITH` edges |
| `Diplomacy.rivals` list | `RIVALS` edges |
| `Diplomacy.sanctions_imposed/received` lists | `SANCTIONS` edges |
| `Diplomacy.diplomatic_tension` dict | `RIVALS.tension` property |
| `Diplomacy.alliances` list | Queryable via `ALLIED_WITH` edges |
| `HistoricalContext.grievances` dict | `RIVALS` edges with causal provenance |
| `HistoricalContext.cultural_ties` dict | `CULTURAL_TIES` edges |

**Retained:** `HistoricalContext.colonial_legacy` and `civilizational_bloc` stay as entity attributes in Esper (they describe the entity, not a relationship).

**Deleted entirely:** The `Diplomacy` component is removed from Esper — every field (`alliances`, `rivals`, `sanctions_imposed`, `sanctions_received`, `diplomatic_tension`) is relational and moves to Kuzu edges. This is a deletion, not a thinning. Domains that currently read Diplomacy fields directly (geopolitics, military, energy, technology, economics) must be rewritten to query the GraphStore instead of Esper. See Phase 1 scope below for details.

**HistoricalContext.grievances migration:** Grievances are currently immutable baseline tensions that don't change during simulation. When migrated to `RIVALS` edges, this immutability must be preserved. `RIVALS` edges created from grievance data carry an additional `immutable: BOOL` flag. The GraphStore rejects mutations to edges where `immutable = true`. This ensures that historical grievances provide a permanent tension floor while dynamic rivalry tension is layered on top via separate mutable `RIVALS` edges.

## 4. Event Stream — Unified Event Architecture

All simulation activity is event-driven. There is no separate tick clock or heartbeat scheduler.

### Event Sources

| Source | Origin Value | Example |
|--------|-------------|---------|
| Scenario YAML | `"scenario"` | "US imposes tariff on China at tick 30" |
| GDELT ingestion | `"gdelt"` | "CAMEO code 170: Russia coerces Ukraine" |
| Scheduled recurring | `"scheduled"` | "Q2 GDP report", "monsoon season", "election cycle" |
| Cascade consequence | `"cascade"` | "supply_chain_disruption triggered by sanctions" |
| Threshold trigger | `"threshold"` | "inflation exceeded 8% — crisis event" |
| Analyst injection | `"hypothetical"` | Manual "what if?" event |

### Scheduled Recurring Events

Replace the current heartbeat system. Each recurring process becomes an event with a recurrence pattern:

| Current Heartbeat | Becomes Event | Recurrence |
|-------------------|---------------|------------|
| Economics (daily) | `economic_daily_update` | Every 1 tick |
| Geopolitics (weekly) | `geopolitical_weekly_review` | Every 7 ticks |
| Military (weekly) | `military_weekly_assessment` | Every 7 ticks |
| Demographics (monthly) | `demographic_monthly_report` | Every 30 ticks |
| Climate (quarterly) | `climate_quarterly_update` | Every 90 ticks |
| Technology (monthly) | `technology_monthly_review` | Every 30 ticks |
| Energy (weekly) | `energy_weekly_update` | Every 7 ticks |
| Social (biweekly) | `social_biweekly_pulse` | Every 14 ticks |
| Media (biweekly) | `media_biweekly_cycle` | Every 14 ticks |
| Regulatory (monthly) | `regulatory_monthly_review` | Every 30 ticks |
| Finance (weekly) | `finance_weekly_update` | Every 7 ticks |
| Corporate (monthly) | `corporate_monthly_report` | Every 30 ticks |

Additionally, new scheduled events not currently modeled:

| Event | Recurrence | Effect |
|-------|------------|--------|
| `season_transition` | Every 90 ticks (quarterly) | Climate, agriculture, energy demand shifts |
| `election_cycle` | Per-entity schedule (2-6 year cycles) | Political stability, policy shifts |
| `harvest_season` | Yearly per agricultural region | Food prices, trade volumes |
| `fiscal_year_end` | Yearly per entity | Budget reviews, spending adjustments |

After a scheduled event fires, the event stream automatically enqueues the next occurrence.

### Event Processing Modes

Not all events need full cascade analysis. Scheduled update events (the heartbeat replacements) just need to run their domain's continuous update logic — they don't represent discrete shocks that cascade through the graph. The ConsequenceEngine distinguishes two processing modes:

| Mode | When Used | What Happens |
|------|-----------|--------------|
| **Cascade** | Discrete events (scenario, GDELT, hypothetical, cascade-triggered, threshold) | Full N-hop graph traversal, multi-attribute effect computation, causal edge writing |
| **Update** | Scheduled recurring events (economic_daily_update, climate_quarterly, etc.) | Domain's continuous update logic runs directly, DuckDB rules evaluated, bounds enforced. No cascade traversal. Causal edges NOT written (these are background processes, not discrete shocks). |

The `origin` field determines the mode: `"scheduled"` events use Update mode; all other origins use Cascade mode. A scheduled event CAN trigger threshold events (e.g., if GDP growth pushes inflation past 8%), and those threshold events DO get full Cascade processing.

### EventStream Class

```
EventStream:
    _queue: priority queue ordered by (tick, priority)

    enqueue(event: Event) -> None
    next() -> Event | None
    schedule_recurring(event_type, source_eid, interval_ticks, start_tick) -> None
    peek() -> Event | None
    is_empty() -> bool
```

### Main Loop

The entire simulation reduces to:

```
while not stream.is_empty():
    event = stream.next()
    consequence_map = consequence_engine.process(event, graph, world)
    apply_state_changes(consequence_map, world)
    apply_structural_mutations(consequence_map, graph)
    for triggered in consequence_map.triggered_events:
        stream.enqueue(triggered)
    history.record(event, consequence_map)
```

No phases. No heartbeat scheduler. No tick-driven clock. One loop.

## 5. Consequence Engine

### Overview

The `ConsequenceEngine` is the central intelligence of the system. It receives an event, traverses the Kuzu graph to discover affected entities and paths, delegates to domains for per-attribute effect computation, classifies consequences, writes causal edges, and returns a `ConsequenceMap` that serves both the simulation loop and the analyst API.

### Cascade Traversal

Traversal proceeds depth by depth, with controls at each level:

**Important: Cypher dialect.** All queries below use **Kuzu's Cypher dialect**, not Neo4j's. Key differences: `label(r)` instead of `type(r)`, inline relationship filters `(r, n | WHERE condition)` instead of `ALL()` predicates, `rels(path)` and `nodes(path)` for path extraction, and integer literals (not parameters) for variable-length bounds. The `GraphStore` class constructs queries dynamically where parameterized depth is needed.

**Depth 0 — Direct targets:**

```cypher
MATCH (source:Entity)-[r]->(target:Entity)
WHERE source.eid = $source_eid AND target.eid = $target_eid
RETURN label(r) AS edge_type, r.*
```

Direct edges between source and target. Confidence: 0.8-0.95.

**Depth 1 — Immediate neighbors:**

```cypher
MATCH (target:Entity)-[r]->(neighbor:Entity)
WHERE target.eid = $target_eid
  AND r.weight > $min_weight
RETURN neighbor.eid, label(r) AS edge_type, r.weight, r.*
```

Entities connected to the target. Confidence attenuated by edge weight: typically 0.4-0.7.

**Depth 2+ — Extended cascade:**

```cypher
-- Note: max_depth is substituted as an integer literal at query construction time
-- (Kuzu does not support parameterized range bounds)
MATCH path = (origin:Entity)-[rels* 2..5 (r, n | WHERE r.weight > $min_weight)]->(affected:Entity)
WHERE origin.eid = $origin_eid
RETURN affected.eid,
       rels(path) AS rel_list,
       nodes(path) AS node_list,
       length(path) AS depth
```

The `GraphStore.cascade_query(origin_eid, max_depth, min_weight)` method constructs this query dynamically, substituting the `max_depth` integer literal. Post-processing in Python extracts edge labels and weight products from the returned path components.

N-hop traversal with per-hop weight filtering. Confidence decreases with depth: product of weights along path, further adjusted by historical accuracy of similar path types.

### Cascade Controls

| Control | Purpose | Default |
|---------|---------|---------|
| `max_depth` | Maximum cascade hops within a single event | 5 |
| `min_weight` | Stop propagating through weak edges | 0.05 |
| `confidence_floor` | Stop when cumulative confidence drops below | 0.01 |
| `cycle_detection` | Don't re-process entity+attribute hit earlier in same cascade | Enabled |
| `max_chain_depth` | Maximum depth of Event→triggers→Event→triggers→Event chains | 10 |
| `per_tick_event_budget` | Maximum cascade-generated events processed per tick | 200 |
| `min_trigger_delay` | Minimum delay_ticks for cascade-triggered events (prevents same-tick infinite loops) | 0.1 |
| `event_dedup_window` | Suppress duplicate triggered events (same type+target) within N ticks | 1.0 |

**Chain depth tracking:** Each event carries a `chain_depth` counter. Scenario/GDELT/scheduled events start at 0. Cascade-triggered events inherit `parent.chain_depth + 1`. Events with `chain_depth >= max_chain_depth` are recorded in the causal graph but not processed by the ConsequenceEngine (their triggered events are suppressed). This prevents Event A → B → C → A infinite loops across the event chain, independent of the within-event cascade depth limit.

**Per-tick budget:** The main loop tracks cascade-generated events processed per tick. When the budget is exhausted, remaining cascade events are deferred to the next tick. This provides a hard ceiling on per-tick compute regardless of cascade topology.

Cycle detection does not suppress the discovery — when a cascade converges on the same entity via two different paths, both paths are recorded. If two paths affect *different* attributes on the same entity (e.g., path A hits Economy.gdp, path B hits Social.stability), both effects are applied independently. If two paths affect the *same* attribute on the same entity, the stronger effect wins and the weaker is recorded but not applied. In both cases, convergence (multiple paths reaching the same entity) is recorded as signal — entities hit by multiple paths are more likely to be significantly affected.

### Multi-Dimensional Effect Computation

The cascade traversal discovers *which entities are reachable via which paths*. Computing *what happens to each attribute* is domain logic.

**DomainEffectResolver interface:**

Each domain implements:

```python
def compute_cascade_effect(
    self,
    entity_eid: int,
    path: list[tuple[str, dict]],  # [(edge_type, edge_properties), ...]
    attenuation: float,
    event: Event,
    world: WorldState,
) -> list[AttributeEffect]:
    """Compute attribute-level effects for an entity reached via this path."""
```

Returns a list of `AttributeEffect`:

```
AttributeEffect:
    component: str     # "Economy"
    field: str         # "gdp"
    delta: float       # -0.03
    horizon: str       # "medium"
```

The edge types in the path determine which domains are consulted:

| Path contains | Domains consulted |
|---------------|-------------------|
| `TRADES_WITH` | Economics, Finance |
| `ALLIED_WITH` | Geopolitics, Military |
| `SUPPLIES` | Energy, Technology, Economics |
| `RIVALS` | Geopolitics, Military, Social |
| `SANCTIONS` | Economics, Finance, Technology |
| `CULTURAL_TIES` | Social, Media |
| `INFLUENCES` | Depends on `influence_type` |
| `BORDERS` | Geopolitics, Military, Climate |
| Mixed path | Union of all relevant domains |

Cross-domain interactions (e.g., GDP drop causes stability pressure) are discovered by evaluating DuckDB rules against the modified state, which may trigger further events that re-enter the stream.

### ConsequenceMap — Output Data Structure

```
ConsequenceMap:
    event_id: int
    event_type: str
    source: str
    target: str | None
    tick: float

    consequences: list[Consequence]
        entity_eid: int
        entity_name: str
        component: str
        field: str
        impact: float
        direction: str           # "increase" | "decrease"
        horizon: str             # "immediate" | "medium" | "long"
        confidence: float
        hop_depth: int
        path: list[str]          # causal chain
        domains_involved: list[str]

    structural_mutations: list[Mutation]
        edge_type: str
        source_eid: int
        target_eid: int
        field: str
        old_value: float
        new_value: float

    triggered_events: list[TriggeredEvent]
        event_type: str
        source_eid: int
        target_eid: int | None
        delay_ticks: float
        probability: float
        mechanism: str
        payload: dict

    summary:
        total_entities_affected: int
        by_horizon: dict[str, int]    # {immediate: N, medium: N, long: N}
        by_magnitude: dict[str, int]  # {major: N, moderate: N, minor: N}
        by_domain: dict[str, int]     # {economy: N, military: N, ...}
        most_affected: list[top 5 entity+field pairs by abs(impact)]
```

### Magnitude Classification

| Category | Criteria |
|----------|----------|
| **Major** | `abs(impact) > 0.10` — significant shift |
| **Moderate** | `0.03 < abs(impact) <= 0.10` — noticeable change |
| **Minor** | `abs(impact) <= 0.03` — detectable but small |

### Horizon Classification

| Category | Criteria |
|----------|----------|
| **Immediate** | hop_depth 0-1, effects manifest within days |
| **Medium** | hop_depth 2, effects manifest within weeks to months |
| **Long** | hop_depth 3+, effects manifest over months to years |

Horizon is further refined by edge type: `CULTURAL_TIES` and `INFLUENCES` edges inherently carry longer lag than `TRADES_WITH` edges at the same hop depth.

## 6. Temporal Layer — Event Sourcing + Time Travel

### Core Principle

The graph at any moment is the result of all events applied up to that moment:

```
World State at tick T = Initial State + apply(events where tick <= T)
```

The event log is append-only. Current state is a materialized view.

### Storage

```
Kuzu Database:
    ├── Entity nodes          (current)
    ├── Event nodes           (append-only, every event ever)
    ├── Structural edges      (current active relationships)
    ├── Causal edges          (AFFECTS, MUTATES, TRIGGERS, CONFIRMED_BY)
    └── Mutation log table:
            event_id    INT64
            edge_type   STRING
            source_eid  INT64
            target_eid  INT64
            field       STRING
            old_value   FLOAT
            new_value   FLOAT
            tick        FLOAT
            action      STRING    -- "create", "update", "dissolve"

Checkpoints (Parquet, periodic):
    └── Full structural edge snapshot every 30 ticks
        (~20-50MB per checkpoint at 5K entities / 200K edges)
```

### Time Travel — Reconstructing State at Tick T

```
1. Find nearest checkpoint before T:
   checkpoint_tick = max(c for c in checkpoints if c <= T)

2. Load checkpoint (structural edge snapshot from Parquet)

3. Replay mutations from checkpoint_tick to T:
   SELECT * FROM mutation_log
   WHERE tick > checkpoint_tick AND tick <= T
   ORDER BY tick ASC

4. Apply mutations sequentially to get exact state at T
```

Reconstruction cost: load one Parquet file (~20-50MB) + replay at most 30 ticks of mutations (typically hundreds of rows). Sub-second on SSD.

### TemporalGraphView

A read-only graph interface at any tick T. The ConsequenceEngine operates on this identically to the live graph:

```
TemporalGraphView:
    _base_tick: float
    _checkpoint: StructuralSnapshot
    _mutations: list[Mutation]

    query(cypher: str, params: dict) -> QueryResult
    get_entity(eid: int) -> EntityView
    get_edges(eid: int, edge_type: str) -> list[EdgeView]
```

### Edge History API

```
edge_history(source_name, target_name, edge_type) ->
    [{tick, field_values, caused_by_event_id}, ...]

explain_edge(source_name, target_name, edge_type) ->
    [{event_id, event_type, tick, mutation_description}, ...]
    -- "The story of this relationship"
```

## 7. Branching — Scenario Forking

### Persistent Branches

Kuzu databases are single-directory file stores. A branch is a directory copy:

```python
shutil.copytree("data/world.kuzu", f"data/branches/{branch_id}.kuzu")
branch_db = kuzu.Database(f"data/branches/{branch_id}.kuzu")
```

At 5K entities + 200K edges, database size is ~100-300MB. Copy takes milliseconds on SSD. Dozens of simultaneous branches are practical.

### Lightweight Branches

For quick "what if?" queries that don't need persistence, a temporary Kuzu database is created (in a temp directory), the state at tick T is materialized into it, the consequence engine runs against it, results are returned, and the temp database is deleted. This ensures the ConsequenceEngine always operates against a real Kuzu instance with full Cypher support, regardless of branch type.

### BranchManager

```
BranchManager:
    create_branch(fork_tick: float, name: str) -> Branch
    list_branches() -> list[BranchSummary]
    delete_branch(branch_id: str) -> None
    compare_branches(branch_a: str, branch_b: str) -> BranchDiff

BranchDiff:
    divergence_tick: float
    entity_diffs: list[{eid, component, field, value_a, value_b, delta}]
    edge_diffs: list[{edge_type, source, target, field, value_a, value_b}]
    event_count_a: int
    event_count_b: int
```

### Scenario YAML Extension

```yaml
name: "Taiwan crisis — early intervention"
fork_from: 100                    # fork main timeline at tick 100
base_branch: "main"              # or another branch name
events:
  - tick: 101
    type: diplomatic_intervention
    source: usa
    target: china
    payload: {severity: heavy}
```

## 8. Evolution Loop — Learning from Reality

### Four-Phase Cycle

```
PREDICT ──▶ OBSERVE ──▶ COMPARE ──▶ CALIBRATE ──▶ (next cycle)
```

### Phase: Predict

Every event processed by the ConsequenceEngine produces consequence predictions stored as `AFFECTS` edges with confidence scores. These are the system's claims about what will happen.

### Phase: Observe

GDELT events stream in and are processed through the same ConsequenceEngine. Additionally, the GDELT ingestor mutates structural edges:

| GDELT Event Type | Graph Mutation |
|-----------------|----------------|
| Cooperation (CAMEO 050-057) | Strengthen `TRADES_WITH` or `ALLIED_WITH` edges |
| Material conflict (CAMEO 190-200) | Increase `RIVALS.tension`, decrease `TRADES_WITH.volume` |
| Sanctions (CAMEO 120-131, 170-175) | Create/strengthen `SANCTIONS` edges |
| Aid (CAMEO 070-072) | Strengthen `INFLUENCES` edges |
| Protest (CAMEO 140-145) | Increase `RIVALS.tension` (internal) |

### Phase: Compare

`PredictionMatcher` scans for GDELT observations matching earlier predictions.

Matching criteria:
- Same entity affected
- Same component.field (e.g., Economy.gdp)
- Same direction (both increase or both decrease)
- Observation falls within predicted horizon window

Outcomes:
| Outcome | Meaning |
|---------|---------|
| `CONFIRMED` | Prediction matched observation, with accuracy delta |
| `MISSED` | Prediction had no matching observation within horizon |
| `SURPRISE` | Observation had no corresponding prediction |
| `PENDING` | Still within horizon window, awaiting observation |

Matches are recorded as `CONFIRMED_BY` edges linking predicted event to observed event.

### Phase: Calibrate

Two learning speeds:

**Fast learning (continuous):**
- Edge weights adjusted via exponential moving average as GDELT observations arrive
- Per-edge-type, per-region accuracy tracking
- Confidence model parameters updated: `confidence(depth, edge_types, region) = base * edge_type_accuracy * region_accuracy`
- Minimum sample size: 10 confirmed/missed predictions before adjusting a path type
- Adjustment bounds: weights clamped to prevent runaway corrections

**Slow learning (periodic, e.g., weekly):**
- Full scipy recalibration of domain coefficients using accumulated prediction accuracy data
- Uses existing `Coefficients` class and `optimizer.py` Bayesian optimization pipeline
- Coefficient search bounds informed by fast learning: well-predicted coefficients get tighter bounds, poorly-predicted get wider exploration
- Results written to YAML + calibration report

### Stability Safeguards

| Safeguard | Purpose |
|-----------|---------|
| Exponential moving average | Single observations don't swing weights |
| Minimum sample size (10+) | Don't adjust based on insufficient data |
| Weight bounds (clamped) | Prevents runaway amplification/suppression |
| Calibration cadence | Full recalibration is periodic, not per-observation |
| G20 penalty | Large-economy drift penalized heavily in objective function |

## 9. API Layer

### Python API

```python
# Core simulation
engine.run(scenario_path, **kwargs) -> Result

# Event analysis (dual-purpose: simulation + analyst)
engine.analyze_event(event_type, source, target, severity, max_depth) -> ConsequenceMap

# Temporal queries
engine.state_at(tick) -> TemporalGraphView
engine.edge_history(source, target, edge_type) -> list[EdgeSnapshot]
engine.explain_edge(source, target, edge_type) -> list[CausalEvent]
engine.entity_causal_history(entity_name) -> list[CausalEvent]

# Branching
engine.create_branch(fork_tick, name) -> Branch
engine.compare_branches(branch_a, branch_b) -> BranchDiff

# Evolution
engine.prediction_accuracy(event_id) -> AccuracyReport
engine.path_type_accuracy(edge_types) -> AccuracyReport
engine.calibration_status() -> CalibrationReport
```

### REST API (FastAPI)

```
POST   /api/analyze                     -- inject event, get ConsequenceMap
GET    /api/event/{id}/consequences     -- consequences of a past event
GET    /api/event/{id}/accuracy         -- predicted vs observed for an event
GET    /api/entity/{name}/causal-history -- all events affecting an entity
GET    /api/timeline/{tick}             -- world state at tick T
GET    /api/edge/{source}/{target}/{type}/history -- edge chronicle
POST   /api/branch                      -- fork timeline
GET    /api/branch/{id}                 -- branch state
GET    /api/branch/compare?a={}&b={}    -- diff two branches
GET    /api/simulate/{scenario}         -- run full simulation (existing, enhanced)
GET    /api/scenarios                   -- list scenarios (existing)
GET    /api/rules                       -- list rules (existing)
GET    /api/calibration/status          -- learning loop health
```

### Dashboard Views

| View | Description |
|------|-------------|
| **Network graph** | Entities as nodes, relationships as edges, colored by type, sized by weight |
| **Consequence tree** | Cascade visualization expanding outward from injected event |
| **Timeline slider** | Scrub through history, watch graph evolve |
| **Branch comparison** | Side-by-side timelines with divergence highlighting |
| **Entity deep-dive** | Causal history for a single entity — what shaped its current state |
| **Prediction accuracy** | Heatmap of prediction accuracy by path type, region, depth |

## 10. Implementation Phases

Each phase produces a fully functional system with clear exit criteria.

### Phase 1: Kuzu Graph Store + Unified Relationships

**Scope:** Kuzu replaces NetworkX DependencyGraph and relationship ECS components. This is the largest phase because it touches the data model that 5 domains depend on.

**Changes:**
- `GraphStore` class wrapping `kuzu.Database` with `get_affected()`, `get_upstream()`, and CRUD methods for all edge types
- Schema: Entity nodes + 8 structural edge types (including `transfer_fn` on `TRADES_WITH`)
- CSV loaders write to Kuzu instead of creating relationship entities in Esper
- `get_affected()` / `get_upstream()` reimplemented as Cypher queries
- Remove: `DependencyGraph` class, `TradeRelationship` component, `Alliance` component, `Diplomacy` component (entirely — all fields are relational)
- Remove `Diplomacy` from rules engine `COMPONENT_MAP` (currently not referenced by any DuckDB rules — verified by audit)
- Domain protocol: `graph: DependencyGraph` parameter becomes `graph: GraphStore` in `update_continuous()` and `handle_event()` signatures
- **Domain rewrites required:**
  - `geopolitics.py` — full rewrite (entire domain built around Diplomacy component iteration)
  - `economics.py` — rewrite sanction/trade_war handlers and trade dependency computation (currently iterates `TradeRelationship` entities)
  - `military.py` — rewrite threshold check that reads `Diplomacy.diplomatic_tension`
  - `energy.py` — rewrite sanction factor logic that reads `Diplomacy.sanctions_received`
  - `technology.py` — rewrite sanction factor logic that reads `Diplomacy.sanctions_received`
- Clean up `EntityRegistry`: trade/alliance entity names no longer registered (they become edges, not entities)
- **Test rewrites:** ~12 of ~30 test files need significant updates to test against GraphStore instead of DependencyGraph/Diplomacy/TradeRelationship. New tests for GraphStore CRUD, Cypher query correctness, and Esper-Kuzu sync integrity.

**No changes to:** Esper ECS (except Diplomacy removal), DuckDB rules engine, TickProcessor, ProvenanceStore, API, dashboard.

**Exit criteria:** `pytest` passes with updated tests. `baseline.yaml` and `sanctions_cascade.yaml` produce equivalent results to pre-Phase-1 system. All structural edges queryable via `GraphStore`.

### Phase 2: Event-Driven Architecture

**Scope:** Tick-driven loop replaced by unified event stream. Heartbeats become scheduled recurring events.

**Changes:**
- `EventStream` class (priority queue, all event sources)
- Scheduled recurring events replace heartbeat system
- Event nodes created in Kuzu for every processed event
- TickProcessor simplified to single event loop
- Remove: `SimulationClock`, heartbeat scheduling in `World`

**No changes to:** Domain logic (method signatures adapt), rules engine, Esper ECS, calibration.

**Exit criteria:** Same simulation results as Phase 1. All continuous processes fire as events.

### Phase 3: Consequence Engine + Multi-Hop Cascades

**Scope:** Core product. `ConsequenceEngine` with N-hop traversal, multi-attribute effects, `ConsequenceMap` output.

**Changes:**
- `ConsequenceEngine` class
- `ConsequenceMap` data structure
- Cypher cascade queries (depth 0 through max_depth)
- `DomainEffectResolver` interface on all domains
- Causal edges: `AFFECTS`, `MUTATES`, `TRIGGERS`
- Event loop: event -> ConsequenceEngine -> state changes + mutations + triggered events

**No changes to:** Esper ECS, DuckDB rules, graph schema.

**Exit criteria:** `sanctions_cascade.yaml` produces multi-hop consequences. Event affecting China cascades to trade partners and their partners. `ConsequenceMap` contains layered results.

### Phase 4: Temporal Layer + Time Travel

**Scope:** Event sourcing, mutation log, checkpoints, temporal reconstruction.

**Changes:**
- Mutation log table in Kuzu
- Checkpoint system (Parquet snapshots every 30 ticks)
- `TemporalGraphView` (read-only graph at any tick T)
- `edge_history()` and `explain_edge()` APIs

**No changes to:** ConsequenceEngine (operates on any graph view), event stream, domains.

**Exit criteria:** Run 365-day simulation. Reconstruct state at tick 100, 200, 300. Verify match. Query edge causal history.

### Phase 5: Branching + Scenario Forking

**Scope:** Fork timelines, inject hypotheticals, compare branches.

**Changes:**
- `BranchManager` (create, list, compare, delete)
- Branch-aware ConsequenceEngine
- `compare_branches()` API
- Scenario YAML `fork_from` field

**No changes to:** ConsequenceEngine (same code path), temporal layer, event stream.

**Exit criteria:** Fork at tick 100. Inject different events in two branches. Compare. Verify isolation.

### Phase 6: GDELT Integration + Evolution Loop

**Scope:** Living system. GDELT -> graph mutations, prediction matching, calibration.

**Changes:**
- Enhanced GDELT ingestor: Event nodes + structural edge mutations
- `PredictionMatcher` (scan for matching observations)
- `CONFIRMED_BY` edges
- Fast learning: edge weight EMA adjustment
- Slow learning: periodic scipy recalibration

**No changes to:** Everything from Phases 1-5.

**Exit criteria:** Ingest 7 days GDELT. Verify edge mutations. Run simulation, make predictions, ingest more GDELT, verify `CONFIRMED_BY` edges.

### Phase 7: API + Dashboard

**Scope:** Full analyst interface.

**Changes:**
- New REST endpoints (analyze, temporal, branching, accuracy)
- Dashboard: network graph, consequence tree, timeline slider, branch comparison, prediction accuracy heatmap

**No changes to:** Core engine.

**Exit criteria:** Analyst can inject event via dashboard, see consequence tree, fork timeline, compare branches, view prediction accuracy.

## 11. Technical Constraints

| Constraint | Detail |
|------------|--------|
| **Laptop execution** | No GPU, no cloud services, no external databases |
| **Kuzu embedded** | In-process, `pip install kuzu`, single-directory storage |
| **DuckDB retained** | Rules engine stays in DuckDB — no migration |
| **Esper retained** | Entity attributes stay in Esper ECS |
| **Zero LLM cost** | No LLM calls in simulation loop or consequence engine |
| **Memory budget** | Graph + ECS + rules for 5K entities fits in ~2GB RAM |
| **Disk budget** | Kuzu DB (~300MB) + checkpoints (~2GB for 3-year sim) + mutation log (~500MB) |
| **Python 3.11+** | Matches existing requirement |
| **New dependency** | `kuzu` (pip-installable, BSD license) |

## 12. Migration Notes

### Sync Between Esper and Kuzu

Esper is source of truth for entity existence. Kuzu Entity nodes are projections:

- On world init: create Kuzu Entity node for every Esper entity
- Entity creation mid-simulation: create in both stores
- Entity deletion: remove from both stores
- Attribute changes: only in Esper (Kuzu doesn't store attributes)
- Relationship changes: only in Kuzu (Esper doesn't store relationships after migration)

**Write ordering:** The ConsequenceEngine always writes to Esper first (attribute changes), then to Kuzu (causal edges, structural mutations). If the Kuzu write fails, the Esper changes stand (state is correct) but causal history is incomplete. This is acceptable — the simulation state is never wrong, only the audit trail may have gaps. A failed Kuzu write is logged as an anomaly.

**Consistency check:** At checkpoint time (every 30 ticks), `GraphStore.verify_sync(world)` asserts that every Kuzu Entity node has a corresponding Esper entity and vice versa. Mismatches are logged as critical errors and halt the simulation in debug mode.

### Backwards Compatibility

- Existing scenario YAML files work unchanged (Phase 2 wraps them in event stream)
- Existing CSV data files work unchanged (Phase 1 loaders write to Kuzu instead of Esper)
- Existing DuckDB rules work unchanged (all phases)
- Existing `aisim.api.run()` works unchanged (internal engine changes are transparent)
- Dashboard continues to work throughout (Phase 7 adds new views)

### Data Migration

Phase 1 handles all data migration:
- `trade.csv` -> `TRADES_WITH` edges (currently creates entities; becomes edges)
- `alliances.csv` -> `ALLIED_WITH` edges (currently creates entities; becomes edges)
- `history.csv` grievances -> `RIVALS` edges, cultural_ties -> `CULTURAL_TIES` edges
- Diplomacy component `rivals`, `sanctions_*`, `diplomatic_tension` -> corresponding edges
