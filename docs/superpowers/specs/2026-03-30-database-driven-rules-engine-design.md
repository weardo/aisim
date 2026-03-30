# Database-Driven Rules Engine (Partial Migration)

**Design Spec v2.0 — 2026-03-30**

## 1. Overview

Replace a majority of hardcoded Python domain logic with a generic rules engine backed by DuckDB. Scalar same-entity effects, event responses, threshold triggers, and decay dynamics become database rows instead of Python code. The engine reads rules from the database, evaluates conditions, applies parameterized effect templates, and records provenance.

**Scope: ~60% of domain logic migrates.** The engine handles scalar same-entity effects, event responses, and thresholds. The remaining ~40% stays in Python: DependencyGraph trade propagation, cross-entity targeting via relationship traversal, dict-typed fields (e.g., `diplomatic_tension`), Taylor Rule and other multi-source computations, and aggregate clamping guards. This is still a massive win: 60% of logic becomes data-driven, queryable, and runtime-modifiable.

**What stays in Python (out of scope for templates):**
- **Trade graph propagation.** The DependencyGraph is a structural mechanism, not a rule. Trade relationship traversal and cascade effects remain in Python.
- **Taylor Rule and multi-source computations.** Too complex for parameterized templates (requires multiple source fields from different components with non-linear combinations).
- **Dict-typed fields.** Geopolitics dict iteration (e.g., `diplomatic_tension[target]`) requires Python loop constructs the engine does not model.
- **Sanction-conditional logic.** Conditional effects gated on active sanctions require relationship graph queries beyond the engine's scope.
- **Cross-entity targeting via relationship graphs.** The engine supports simple scope selectors (see Section 2.1) but relationship-based traversal (e.g., "all trade partners of source") stays in Python.

**Migration strategy:** Gradual. Rules run alongside existing Python domains. Each rule is enabled one at a time, verified against Python output, then the Python code is disabled. No big-bang rewrite.

**End state:** Adding "AI disrupts labor markets" = INSERT a row. No Python changes. The simulation's migratable logic is queryable, auditable, and modifiable at runtime.

## 2. Database Schema

Single DuckDB database at `data/simulation.duckdb`. All 6 tables in one file.

### 2.1 Rules Table (continuous effects)

```sql
CREATE TABLE rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    category TEXT NOT NULL,              -- 'cross_domain', 'internal', 'decay', 'floor'
    source_component TEXT NOT NULL,      -- 'Military', 'Economy', 'Social', etc.
    source_field TEXT NOT NULL,          -- 'spending_gdp_ratio', 'unrest_level', etc.
    source_field_2 TEXT,                 -- nullable second source field (for compound_boost)
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,           -- template name (see Section 3)
    threshold REAL DEFAULT 0,           -- source_field must exceed this to activate
    coefficient_name TEXT REFERENCES coefficients(name),
    magnitude REAL DEFAULT 0,           -- fixed multiplier for templates that need it
    period REAL DEFAULT 365,            -- time scaling denominator (365=annual, 90=seasonal)
    floor_value REAL,                   -- for decay/floor templates
    min_value REAL,                     -- per-rule output clamp (lower bound)
    max_value REAL,                     -- per-rule output clamp (upper bound)
    scope TEXT DEFAULT 'same_entity',   -- 'same_entity', 'source_only', 'target_only',
                                        --  'both', 'rivals', 'all_except_source', 'all'
    execution_order INTEGER DEFAULT 100, -- lower numbers execute first; rules with
                                         -- ordering dependencies must have explicit values
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

**Scope values:** `same_entity` (default, source and target are the same entity), `source_only` / `target_only` / `both` (for event-initiated effects), `rivals` (all entities with rivalry relationship -- relationship resolution stays in Python), `all_except_source`, `all`. Note: scopes that require trade-relationship traversal (e.g., "all trade partners") stay in Python.

**Execution order:** Rules execute in `execution_order ASC, id ASC` order. When one rule's output feeds another rule's input within the same tick, assign explicit ordering values. Document ordering dependencies in the rule's `description` field.

### 2.2 Event Rules Table (discrete event responses)

```sql
CREATE TABLE event_rules (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL,
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,           -- 'shock_multiply', 'shock_add', 'shock_set'
    coefficient_name TEXT REFERENCES coefficients(name),
    magnitude REAL DEFAULT 0,
    scope TEXT DEFAULT 'source_only',    -- 'source_only', 'target_only', 'both', 'all'
    severity_key TEXT,                  -- payload key for severity-based magnitude
    magnitude_map TEXT,                 -- JSON: {"light": -0.2, "moderate": -0.5, "heavy": -0.8}
                                        -- Values are signed: negative = reduction, positive = increase
    min_value REAL,                     -- per-rule output clamp (lower bound)
    max_value REAL,                     -- per-rule output clamp (upper bound)
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

**`magnitude_map` sign convention:** Values in the map are signed magnitudes applied directly. Negative values reduce the target (e.g., `{"heavy": -0.8}` means multiply by `1 + (-0.8) = 0.2`, an 80% reduction). Positive values increase it. This avoids ambiguity about whether a value represents a "reduction factor" or an "absolute change".

### 2.3 Threshold Rules Table (event triggers)

```sql
CREATE TABLE threshold_rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    source_component TEXT NOT NULL,
    source_field TEXT NOT NULL,
    operator TEXT NOT NULL,              -- '>', '<', '>=', '<='
    threshold REAL NOT NULL,
    source_field_2 TEXT,                 -- nullable second condition field
    operator_2 TEXT,                     -- '>', '<', '>=', '<='
    threshold_2 REAL,                    -- threshold for second condition
    condition_logic TEXT DEFAULT 'AND',  -- 'AND' or 'OR' for combining conditions
    emit_event TEXT NOT NULL,
    cooldown_days REAL DEFAULT 30,
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

**Multi-field conditions:** When `source_field_2` is non-NULL, both conditions are evaluated and combined with `condition_logic`. Example: emit `economic_crisis` when unemployment > 0.25 OR gdp_growth < -0.05.

### 2.4 Coefficients Table

```sql
CREATE TABLE coefficients (
    name TEXT PRIMARY KEY,
    value REAL NOT NULL,
    default_value REAL NOT NULL,
    lower_bound REAL,
    upper_bound REAL,
    description TEXT
);
```

### 2.5 Entities Table

```sql
CREATE TABLE entities (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    entity_type TEXT NOT NULL,           -- 'nation', 'corporation', 'alliance', etc.
    metadata TEXT                        -- JSON for extra fields
);
```

**Population:** The entities table is populated from `EntityRegistry` at startup. It is NOT a separate source of truth -- `EntityRegistry` remains authoritative. The table exists to enable SQL joins in provenance queries and dashboard views.

### 2.6 Events Table

```sql
CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    tick REAL NOT NULL,
    date TEXT,
    event_type TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT,
    payload TEXT,                        -- JSON
    priority INTEGER DEFAULT 1
);
```

## 3. Effect Templates

~14 parameterized templates covering the migratable simulation equations:

### 3.1 linear_drag
```
new = target_value + (-(source_value - threshold) * coefficient * target_value * dt / period)
```
Activation: only when `source_value > threshold`.
Use: military spending drag, corruption drag, instability drag, interest rate drag, climate drag, aging drag.

### 3.2 proportional_boost
```
new = target_value + (source_value * coefficient * target_value * dt / period)
```
Use: business freedom boost, digital infrastructure boost, population growth boost.

### 3.3 compound_boost
```
new = target_value + (source_a * source_b * coefficient * target_value * dt / period)
```
Requires two source fields. `source_field` is the primary; `source_field_2` (nullable column on the rules table) is the secondary.
Use: tech_gdp_boost (innovation_index * rd_spending_gdp).

### 3.4 multiplicative
```
new = target_value * (1 - coefficient * source_value * dt / period)
```
Use: renewable share reduces emissions.

### 3.5 pressure
```
new = target_value + (coefficient * source_value * dt / period)
```
Use: exchange rate from trade deficit, foreign reserves pressure.

### 3.6 linear_pressure
```
new = target_value + (source_value - threshold) * coefficient * dt / period
```
Additive effect proportional to source deviation from threshold. Unlike `linear_drag`, does not multiply by `target_value`.
Use: direct additive pressures where the effect size is independent of the current target level.

### 3.7 self_growth
```
new = target_value + rate * target_value * dt / period
```
`magnitude` = rate. Self-referential growth/decline with no external source dependency.
Use: baseline GDP growth, population natural growth, any compounding process.

### 3.8 shock_multiply
```
new = target_value * (1 + magnitude)
```
Use: pandemic GDP shock (-5%), financial crisis (-3%), trade war volume reduction.

### 3.9 shock_add
```
new = target_value + magnitude
```
Use: coup stability drop (-0.4), protest unrest increase (+0.1), inflation spike (+0.05).

### 3.10 shock_set
```
new = magnitude
```
Use: regime change resets trust to 0.3.

### 3.11 decay
```
new = max(target_value - rate * dt / period, floor_value or 0)
```
`magnitude` = rate. `floor_value` = minimum.
Use: tension decay, unrest decay, readiness decay.

### 3.12 floor_enforce
```
new = max(target_value, floor_value)
```
Use: grievance-based tension floors.

### 3.13 conditional_decay
```
if source_value < threshold:
    new = target_value + recovery_rate * dt / period  (recovery)
elif source_value > threshold:
    new = target_value - erosion_rate * dt / period  (erosion)
```
Use: stability recovery when unrest is low.

### 3.14 Stock Market Conditionals

Stock market conditional effects (e.g., "if market is bullish, boost consumer confidence; if bearish, reduce it") are expressed as **two rules with complementary thresholds** rather than a single conditional template:

```
Rule A: source=stock_index, threshold=0.6, operator='>', effect=proportional_boost on confidence
Rule B: source=stock_index, threshold=0.4, operator='<', effect=linear_drag on confidence
```

This avoids a dedicated conditional template while preserving the behavior.

## 4. Aggregate Clamping

### 4.1 Problem

Multiple rules may target the same entity+field in a single tick. Without guardrails, combined deltas can overshoot realistic bounds (e.g., three rules each reducing GDP by 3% = 9% in one tick).

### 4.2 Mechanism

The engine tracks the **original value** of each entity+field before any rules fire in a given tick. After all continuous rules have been applied for that entity+field, it clamps the **total delta**:

```python
# After all rules for a given entity+field have fired:
original = self._original_values[(eid, component, field)]
current = self._get_field(world, eid, component, field)
total_delta = current - original

# Clamp total delta to configured bounds (e.g., GDP cannot change more than +/-10% per tick)
if abs(total_delta) > max_delta:
    clamped = original + math.copysign(max_delta, total_delta)
    self._set_field(world, eid, component, field, clamped)
```

Aggregate clamp bounds are configured per field in a lookup table loaded at init. Fields without explicit bounds use a default maximum delta of 10% of the original value.

## 5. Rule Engine

### 5.1 Core Class

```python
class RuleEngine:
    def __init__(self, db_path: str):
        self.db = duckdb.connect(db_path, read_only=True)
        self._cooldowns: dict[tuple[int, str], float] = {}

        # Load all rules once at init (not per tick)
        self._continuous_rules = self.db.execute(
            "SELECT * FROM rules WHERE enabled ORDER BY execution_order, id"
        ).fetchall()
        self._event_rules_by_type: dict[str, list] = {}
        for r in self.db.execute("SELECT * FROM event_rules WHERE enabled").fetchall():
            self._event_rules_by_type.setdefault(r.event_type, []).append(r)
        self._threshold_rules = self.db.execute(
            "SELECT * FROM threshold_rules WHERE enabled"
        ).fetchall()
        self._coefficients = {
            row.name: row.value
            for row in self.db.execute("SELECT name, value FROM coefficients").fetchall()
        }

        self._templates = {
            "linear_drag": self._linear_drag,
            "proportional_boost": self._proportional_boost,
            "compound_boost": self._compound_boost,
            "multiplicative": self._multiplicative,
            "pressure": self._pressure,
            "linear_pressure": self._linear_pressure,
            "self_growth": self._self_growth,
            "shock_multiply": self._shock_multiply,
            "shock_add": self._shock_add,
            "shock_set": self._shock_set,
            "decay": self._decay,
            "floor_enforce": self._floor_enforce,
            "conditional_decay": self._conditional_decay,
        }

        # Component cache (populated per tick)
        self._component_cache: dict[tuple[int, str], object] = {}

        # Aggregate clamp tracking (populated per tick)
        self._original_values: dict[tuple[int, str, str], float] = {}

        # Validate all rules at startup
        self._validate_rules()
```

### 5.2 Startup Validation

```python
def _validate_rules(self):
    """Validate all rules reference valid templates, components, and fields."""
    errors = []

    for rule in self._continuous_rules:
        if rule.effect_type not in self._templates:
            errors.append(f"Rule '{rule.name}': unknown template '{rule.effect_type}'")
        if rule.source_component not in COMPONENT_MAP:
            errors.append(f"Rule '{rule.name}': unknown component '{rule.source_component}'")
        if rule.target_component not in COMPONENT_MAP:
            errors.append(f"Rule '{rule.name}': unknown component '{rule.target_component}'")
        if rule.coefficient_name and rule.coefficient_name not in self._coefficients:
            errors.append(f"Rule '{rule.name}': unknown coefficient '{rule.coefficient_name}'")
        if rule.effect_type == "compound_boost" and not rule.source_field_2:
            errors.append(f"Rule '{rule.name}': compound_boost requires source_field_2")

    for event_type, rules in self._event_rules_by_type.items():
        for rule in rules:
            if rule.effect_type not in self._templates:
                errors.append(f"Event rule {rule.id}: unknown template '{rule.effect_type}'")
            if rule.target_component not in COMPONENT_MAP:
                errors.append(f"Event rule {rule.id}: unknown component '{rule.target_component}'")

    if errors:
        raise ValueError(
            f"Rule validation failed with {len(errors)} errors:\n" +
            "\n".join(f"  - {e}" for e in errors)
        )
```

### 5.3 Component Caching

```python
def _get_component_cached(self, world, eid, component_name):
    """Cache component lookups per tick to avoid redundant get_component calls."""
    key = (eid, component_name)
    if key not in self._component_cache:
        comp_type = COMPONENT_MAP.get(component_name)
        if comp_type is None:
            self._component_cache[key] = None
        else:
            self._component_cache[key] = world.get_component(eid, comp_type)
    return self._component_cache[key]

def _clear_tick_caches(self):
    """Clear per-tick caches. Call at start of each tick."""
    self._component_cache.clear()
    self._original_values.clear()
```

### 5.4 Continuous Rule Processing

```python
def process_continuous_rules(self, world, dt, current_time):
    self._clear_tick_caches()

    changes = []
    for rule in self._continuous_rules:
        coeff = self._coefficients.get(rule.coefficient_name, rule.magnitude)
        template_fn = self._templates[rule.effect_type]

        for eid in self._entities_with_components(world,
                rule.source_component, rule.target_component):
            source_val = self._get_field(world, eid, rule.source_component, rule.source_field)
            target_val = self._get_field(world, eid, rule.target_component, rule.target_field)

            if source_val is None or target_val is None:
                continue

            # Track original value for aggregate clamping
            clamp_key = (eid, rule.target_component, rule.target_field)
            if clamp_key not in self._original_values:
                self._original_values[clamp_key] = target_val

            source_b = None
            if rule.source_field_2:
                source_b = self._get_field(world, eid, rule.source_component, rule.source_field_2)

            new_val = template_fn(
                source_value=source_val, target_value=target_val,
                coefficient=coeff, threshold=rule.threshold,
                magnitude=rule.magnitude, dt=dt, period=rule.period,
                floor=rule.floor_value, source_b=source_b,
            )

            # Per-rule clamp
            if rule.min_value is not None:
                new_val = max(new_val, rule.min_value)
            if rule.max_value is not None:
                new_val = min(new_val, rule.max_value)

            if new_val != target_val:
                self._set_field(world, eid, rule.target_component, rule.target_field, new_val)
                changes.append(StateChange(
                    tick=current_time, entity_id=eid,
                    component=rule.target_component, field=rule.target_field,
                    old_value=target_val, new_value=new_val,
                    domain="rule_engine", trigger=f"rule:{rule.name}",
                ))

    # Aggregate clamping pass
    self._apply_aggregate_clamps(world, changes)

    return changes
```

### 5.5 Event Processing

```python
def process_event(self, event, world):
    event_rules = self._event_rules_by_type.get(event.event_type, [])

    changes = []
    for rule in event_rules:
        entities = self._resolve_scope(event, rule.scope, world)
        magnitude = self._resolve_magnitude(event, rule)
        template_fn = self._templates[rule.effect_type]

        coeff = self._coefficients.get(rule.coefficient_name, 0)

        for eid in entities:
            target_val = self._get_field(world, eid, rule.target_component, rule.target_field)
            if target_val is None:
                continue

            new_val = template_fn(
                source_value=0, target_value=target_val,
                coefficient=coeff, threshold=0,
                magnitude=magnitude, dt=0, period=1,
                floor=None, source_b=None,
            )

            # Per-rule clamp
            if rule.min_value is not None:
                new_val = max(new_val, rule.min_value)
            if rule.max_value is not None:
                new_val = min(new_val, rule.max_value)

            self._set_field(world, eid, rule.target_component, rule.target_field, new_val)
            changes.append(StateChange(...))

    return changes
```

### 5.6 Threshold Processing

```python
def check_thresholds(self, world, current_time):
    events = []
    for rule in self._threshold_rules:
        for eid in self._entities_with_component(world, rule.source_component):
            value = self._get_field(world, eid, rule.source_component, rule.source_field)
            if value is None:
                continue

            condition_met = self._evaluate_condition(value, rule.operator, rule.threshold)

            # Multi-field condition
            if rule.source_field_2 and condition_met is not None:
                value_2 = self._get_field(world, eid, rule.source_component, rule.source_field_2)
                if value_2 is not None:
                    cond_2 = self._evaluate_condition(value_2, rule.operator_2, rule.threshold_2)
                    if rule.condition_logic == 'OR':
                        condition_met = condition_met or cond_2
                    else:  # AND
                        condition_met = condition_met and cond_2

            if condition_met:
                if self._can_fire(eid, rule.emit_event, current_time, rule.cooldown_days):
                    events.append(SimEvent(
                        time=current_time + 1.0, priority=1,
                        event_type=rule.emit_event,
                        source=eid, target=None, payload={},
                    ))

    return events
```

### 5.7 Field Access

```python
# Component name -> type mapping (built once at init from world state)
COMPONENT_MAP = {
    "Economy": Economy, "Military": Military, "Social": Social,
    "Finance": Finance, "Technology": Technology, "Climate": Climate,
    "Energy": Energy, "Demographics": Demographics, "Diplomacy": Diplomacy,
    "Regulatory": Regulatory, "Media": Media, "Corporation": Corporation,
    "HistoricalContext": HistoricalContext,
}

def _get_field(self, world, eid, component_name, field_name):
    comp = self._get_component_cached(world, eid, component_name)
    if comp is None:
        return None
    return getattr(comp, field_name, None)

def _set_field(self, world, eid, component_name, field_name, value):
    comp = self._get_component_cached(world, eid, component_name)
    if comp is not None:
        setattr(comp, field_name, value)
```

### 5.8 Provenance Batching

```python
def _batch_provenance(self, changes):
    """Batch state changes by entity+field per tick, recording net change only.

    Instead of recording every intermediate change (which would explode memory
    with ~42 rules * ~20 entities per tick), record one provenance entry per
    entity+field per tick with the net delta and a list of contributing rules.
    """
    batched = {}
    for change in changes:
        key = (change.tick, change.entity_id, change.component, change.field)
        if key not in batched:
            batched[key] = StateChange(
                tick=change.tick, entity_id=change.entity_id,
                component=change.component, field=change.field,
                old_value=change.old_value, new_value=change.new_value,
                domain="rule_engine", trigger=change.trigger,
            )
        else:
            existing = batched[key]
            existing.new_value = change.new_value
            existing.trigger += f",{change.trigger}"

    return list(batched.values())
```

## 6. Integration with Existing System

### 6.1 TickProcessor Changes

The TickProcessor gains a `RuleEngine` reference. During each tick:

```
Phase 1 (DISCRETE):
    1. Python domain.handle_event (for unregistered event types)
    2. RuleEngine.process_event (for registered event types)

Phase 2 (CONTINUOUS):
    1. Python domain.update_continuous (for unmigrated rules)
    2. RuleEngine.process_continuous_rules (for migrated rules)

Phase 3 (RESOLUTION):
    1. Bounds enforcement (unchanged)
    2. Python domain.check_thresholds (for unmigrated thresholds)
    3. RuleEngine.check_thresholds (for migrated thresholds)
```

### 6.2 Migration Flag

Each Python effect has a corresponding rule in the database. When migrating, the skip logic is organized **by domain, not by individual rule**:

```python
# In economics.py update_continuous:
if world.rule_engine_handles_domain("economics_cross_domain"):
    pass  # All economics cross-domain effects handled by rules engine
else:
    # existing Python code for ALL economics cross-domain effects
    cross_domain -= world.coefficients.military_gdp_drag * ...
    cross_domain += world.coefficients.business_freedom_boost * ...
    # ... etc
```

When all rules for a domain are enabled, skip that domain's `update_continuous` entirely. This replaces 42 individual if-block checks with 8 domain-level checks (one per domain: economics, military, social, finance, technology, climate, energy, demographics).

### 6.3 Coefficients Sync

The database is the **source of truth for coefficient values during runtime**. At startup, the `Coefficients` dataclass reads its values from the database:

```python
class Coefficients:
    def __init__(self, db_path=None):
        if db_path and os.path.exists(db_path):
            self._load_from_db(db_path)
        else:
            self._load_defaults()
```

During migration, any coefficient change made via the dashboard writes to the database. The dataclass is a read cache, not a separate source of truth.

### 6.4 Entity Registry Sync

```python
# At startup, populate entities table from EntityRegistry
def sync_entities(world, db):
    for eid, name, etype in world.entity_registry.all_entities():
        db.execute(
            "INSERT OR REPLACE INTO entities (id, name, entity_type) VALUES (?, ?, ?)",
            [eid, name, etype]
        )
```

### 6.5 World Changes

```python
class World:
    def __init__(self, ...):
        ...
        # Initialize rule engine if database exists
        db_path = os.path.join(self.scenario.base_data, "..", "simulation.duckdb")
        if os.path.exists(db_path):
            self.rule_engine = RuleEngine(db_path)
            sync_entities(self, self.rule_engine.db)
        else:
            self.rule_engine = None
```

## 7. Database Population

### 7.1 Initial Population Script

A script reads the current Python domain code and generates corresponding SQL INSERTs:

```python
def populate_rules_db(db_path):
    """Generate the rules database from current hardcoded values."""

    con = duckdb.connect(db_path)
    # Create all tables
    con.execute(SCHEMA_SQL)

    # Continuous rules (~42 rules from current Python code)
    rules = [
        ("military_spending_drags_gdp", "cross_domain",
         "Military", "spending_gdp_ratio", None,
         "Economy", "gdp",
         "linear_drag", 0.02, "military_gdp_drag", 0, 365, None, None, None,
         "same_entity", 100, False,
         "Dunne-Tian: excess military spending reduces GDP growth"),

        ("war_drags_gdp", "cross_domain",
         "Military", "active_conflicts", None,
         "Economy", "gdp",
         "linear_drag", 0, "war_gdp_drag", 0, 365, None, None, None,
         "same_entity", 100, False,
         "RAND: active conflicts reduce GDP"),

        # ... all ~42 continuous rules
    ]

    # Event rules (~38 from current handlers)
    event_rules = [
        ("sanction_imposed", "TradeRelationship", "volume",
         "shock_multiply", None, 0, "source_only",
         "severity", '{"light": -0.2, "moderate": -0.5, "heavy": -0.8}',
         None, None,
         "Sanctions reduce trade volume by severity"),

        ("pandemic", "Economy", "gdp",
         "shock_multiply", None, -0.05, "source_only",
         None, None, None, None,
         "Pandemic GDP shock on source nation"),

        # ... all ~38 event rules
    ]

    # Threshold rules (~12 from current check_thresholds)
    threshold_rules = [
        ("protest_from_unrest", "Social", "unrest_level",
         ">", 0.7, None, None, None, None,
         "protest", 30,
         "High unrest triggers protest event"),

        ("economic_crisis_trigger", "Economy", "unemployment",
         ">", 0.25, None, None, None, None,
         "economic_crisis", 30,
         "Very high unemployment triggers economic crisis"),

        # ... all ~12 threshold rules
    ]

    # Coefficients (22 from current Coefficients dataclass)
    # Read from Coefficients() defaults + SEARCH_BOUNDS

    con.close()
```

### 7.2 Seed Data File

Create `scripts/populate_rules_db.py` that generates `data/simulation.duckdb` with all current rules as disabled entries. Running migration enables them one by one.

## 8. Observability

### 8.1 Rule Impact Tracking

Every state change from a rule carries `trigger="rule:{rule_name}"` in the provenance (batched per entity+field per tick). This enables:

```sql
-- Most impactful rules by GDP change
SELECT r.name, COUNT(*) as fires, SUM(ABS(new_value - old_value)) as total_impact
FROM provenance p JOIN rules r ON p.trigger LIKE '%rule:' || r.name || '%'
WHERE p.field = 'gdp'
GROUP BY r.name ORDER BY total_impact DESC;
```

### 8.2 Dashboard Integration

The Streamlit dashboard gains a "Rules Explorer" tab:
- List all rules, sortable by category/impact/enabled status
- Click a rule to see its effect across nations over time
- Add/edit/disable rules through the UI
- Show which rules fired each tick

## 9. Migration Plan

| Phase | Rules Migrated | Python Code Disabled | Test |
|-------|---------------|---------------------|------|
| 0 | Build engine + schema | None | Engine parses all rules, validation passes |
| 1 | ~42 continuous effects | 8 domain-level update_continuous blocks | Output diff < 1% at 365-day level |
| 2 | ~38 event handlers | handle_event methods | Event response matches |
| 3 | ~12 thresholds + decays | check_thresholds | Same events emitted |
| 4 | Domain internals (where applicable) | Applicable domain code | Full regression test |

Each phase is independently shippable. Phase 0 has zero behavior change.

**What does NOT migrate (stays in Python permanently):**
- Trade graph propagation (DependencyGraph)
- Dict-typed field iteration (diplomatic_tension, etc.)
- Taylor Rule interest rate computation
- Sanction-conditional logic
- Cross-entity relationship-based targeting
- Any effect requiring multi-component multi-entity source data

## 10. Implementation Order

| Step | What | Depends On | Estimate |
|------|------|-----------|----------|
| 1 | DuckDB schema + RuleEngine class with ~14 templates | Nothing | 3h |
| 2 | Field access (get/set with component caching) | Step 1 | 1h |
| 3 | Population script (current rules -> database) | Steps 1-2 | 2h |
| 4 | TickProcessor integration (rule engine alongside domains) | Steps 1-3 | 2h |
| 5 | Domain-level migration flags (8 domain checks) | Step 4 | 2h |
| 6 | Migrate ~42 continuous rules (enable + verify) | Step 5 | 4h |
| 7 | Migrate ~38 event rules | Step 5 | 3h |
| 8 | Migrate ~12 threshold rules | Step 5 | 1h |
| 9 | Dashboard rules explorer | Steps 6-8 | 2h |
| 10 | Remove disabled Python code (migratable portion only) | Steps 6-8 verified | 1h |

## 11. Constraints

- DuckDB already installed (no new dependencies)
- Single database file at `data/simulation.duckdb`
- Rules loaded once at init, cached in Python (no per-tick queries)
- Coefficients: database is source of truth at runtime; `Coefficients` dataclass reads from DB at startup
- Entities table populated from `EntityRegistry` at startup (not a separate source of truth)
- All existing 217 tests must continue to pass throughout migration
- Dashboard rules explorer is deferred to after core migration
- Foreign keys enforced: `coefficient_name REFERENCES coefficients(name)`

## 12. Testing Strategy

- **Template unit tests**: Each of ~14 templates tested with known inputs/outputs
- **Rule parity tests**: For each migrated rule, run Python-only vs rule-only, assert output matches within **1% tolerance at 365-day level** (not 0.1% per-tick; floating-point accumulation across 365 ticks makes per-tick exactness impractical)
- **Integration test**: Full 365-day simulation with all migratable rules in database, compare against Python-only baseline
- **Regression test**: All 217 existing tests pass with rules engine active
- **Rule validation**: Runs in `RuleEngine.__init__()` -- checks all rules reference valid component names, field names, templates, and coefficients
- **Aggregate clamp tests**: Verify that multiple rules targeting the same field do not exceed configured delta bounds
