# Database-Driven Rules Engine

**Design Spec v1.0 — 2026-03-30**

## 1. Overview

Replace hardcoded Python domain logic with a generic rules engine backed by DuckDB. All cross-domain effects, event responses, threshold triggers, and decay dynamics become database rows instead of Python code. The engine reads rules from the database, evaluates conditions, applies parameterized effect templates, and records provenance.

**Migration strategy:** Gradual. Rules run alongside existing Python domains. Each rule is enabled one at a time, verified against Python output, then the Python code is disabled. No big-bang rewrite.

**End state:** Adding "AI disrupts labor markets" = INSERT a row. No Python changes. The simulation's logic is queryable, auditable, and modifiable at runtime.

## 2. Database Schema

Single DuckDB database at `data/simulation.duckdb`. All 6 tables in one file.

### 2.1 Rules Table (continuous cross-domain effects)

```sql
CREATE TABLE rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    category TEXT NOT NULL,              -- 'cross_domain', 'internal', 'decay', 'floor'
    source_component TEXT NOT NULL,      -- 'Military', 'Economy', 'Social', etc.
    source_field TEXT NOT NULL,          -- 'spending_gdp_ratio', 'unrest_level', etc.
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,           -- template name (see Section 3)
    threshold REAL DEFAULT 0,           -- source_field must exceed this to activate
    coefficient_name TEXT,              -- references coefficients table (NULL = use magnitude)
    magnitude REAL DEFAULT 0,           -- fixed multiplier for templates that need it
    period REAL DEFAULT 365,            -- time scaling denominator (365=annual, 90=seasonal)
    floor_value REAL,                   -- for decay/floor templates
    scope TEXT DEFAULT 'same_entity',   -- 'same_entity', 'all'
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

### 2.2 Event Rules Table (discrete event responses)

```sql
CREATE TABLE event_rules (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL,
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,           -- 'shock_multiply', 'shock_add', 'shock_set'
    magnitude REAL DEFAULT 0,
    scope TEXT DEFAULT 'source_only',    -- 'source_only', 'target_only', 'both', 'all'
    severity_key TEXT,                  -- payload key for severity-based magnitude
    severity_map TEXT,                  -- JSON: {"light": 0.8, "heavy": 0.2}
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

### 2.3 Threshold Rules Table (event triggers)

```sql
CREATE TABLE threshold_rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    source_component TEXT NOT NULL,
    source_field TEXT NOT NULL,
    operator TEXT NOT NULL,              -- '>', '<', '>=', '<='
    threshold REAL NOT NULL,
    emit_event TEXT NOT NULL,
    cooldown_days REAL DEFAULT 30,
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);
```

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

10 parameterized templates that cover all current simulation equations:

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
Requires two source fields (stored as `source_field` = "field_a,field_b").
Use: tech_gdp_boost (innovation_index * rd_spending_gdp).

### 3.4 multiplicative
```
new = target_value * (1 - coefficient * source_value * dt / period)
```
Use: renewable share reduces emissions.

### 3.5 smoothed_target
```
target_computed = f(source_values)  -- defined by magnitude/threshold
new = rho * target_value + (1 - rho) * target_computed
```
`coefficient` = rho (smoothing factor).
Use: Taylor Rule interest rate.

### 3.6 pressure
```
new = target_value + (coefficient * source_value * dt)
```
Use: exchange rate from trade deficit.

### 3.7 shock_multiply
```
new = target_value * (1 + magnitude)
```
Use: pandemic GDP shock (-5%), financial crisis (-3%), trade war volume reduction.

### 3.8 shock_add
```
new = target_value + magnitude
```
Use: coup stability drop (-0.4), protest unrest increase (+0.1), inflation spike (+0.05).

### 3.9 shock_set
```
new = magnitude
```
Use: regime change resets trust to 0.3.

### 3.10 decay
```
new = max(target_value - rate * dt / period, floor_value or 0)
```
`magnitude` = rate. `floor_value` = minimum.
Use: tension decay, unrest decay, readiness decay.

### 3.11 floor_enforce
```
new = max(target_value, floor_value)
```
Use: grievance-based tension floors.

### 3.12 conditional_decay
```
if source_value < threshold:
    new = target_value + recovery_rate * dt / period  (recovery)
elif source_value > threshold:
    new = target_value - erosion_rate * dt / period  (erosion)
```
Use: stability recovery when unrest is low.

## 4. Rule Engine

### 4.1 Core Class

```python
class RuleEngine:
    def __init__(self, db_path: str):
        self.db = duckdb.connect(db_path, read_only=True)
        self._cooldowns: dict[tuple[int, str], float] = {}
        self._templates = {
            "linear_drag": self._linear_drag,
            "proportional_boost": self._proportional_boost,
            "compound_boost": self._compound_boost,
            "multiplicative": self._multiplicative,
            "smoothed_target": self._smoothed_target,
            "pressure": self._pressure,
            "shock_multiply": self._shock_multiply,
            "shock_add": self._shock_add,
            "shock_set": self._shock_set,
            "decay": self._decay,
            "floor_enforce": self._floor_enforce,
            "conditional_decay": self._conditional_decay,
        }
```

### 4.2 Continuous Rule Processing

```python
def process_continuous_rules(self, world, dt, current_time):
    rules = self.db.execute(
        "SELECT * FROM rules WHERE enabled ORDER BY id"
    ).fetchall()

    changes = []
    for rule in rules:
        coeff = self._get_coefficient(rule.coefficient_name)
        template_fn = self._templates[rule.effect_type]

        for eid in self._entities_with_components(world,
                rule.source_component, rule.target_component):
            source_val = self._get_field(world, eid, rule.source_component, rule.source_field)
            target_val = self._get_field(world, eid, rule.target_component, rule.target_field)

            if source_val is None or target_val is None:
                continue

            new_val = template_fn(
                source_value=source_val, target_value=target_val,
                coefficient=coeff, threshold=rule.threshold,
                magnitude=rule.magnitude, dt=dt, period=rule.period,
                floor=rule.floor_value,
            )

            if new_val != target_val:
                self._set_field(world, eid, rule.target_component, rule.target_field, new_val)
                changes.append(StateChange(
                    tick=current_time, entity_id=eid,
                    component=rule.target_component, field=rule.target_field,
                    old_value=target_val, new_value=new_val,
                    domain="rule_engine", trigger=f"rule:{rule.name}",
                ))

    return changes
```

### 4.3 Event Processing

```python
def process_event(self, event, world):
    event_rules = self.db.execute(
        "SELECT * FROM event_rules WHERE event_type = ? AND enabled",
        [event.event_type]
    ).fetchall()

    changes = []
    for rule in event_rules:
        entities = self._resolve_scope(event, rule.scope, world)
        magnitude = self._resolve_magnitude(event, rule)
        template_fn = self._templates[rule.effect_type]

        for eid in entities:
            target_val = self._get_field(world, eid, rule.target_component, rule.target_field)
            if target_val is None:
                continue

            new_val = template_fn(
                source_value=0, target_value=target_val,
                coefficient=0, threshold=0,
                magnitude=magnitude, dt=0, period=1,
                floor=None,
            )

            self._set_field(world, eid, rule.target_component, rule.target_field, new_val)
            changes.append(StateChange(...))

    return changes
```

### 4.4 Threshold Processing

```python
def check_thresholds(self, world, current_time):
    threshold_rules = self.db.execute(
        "SELECT * FROM threshold_rules WHERE enabled"
    ).fetchall()

    events = []
    for rule in threshold_rules:
        for eid in self._entities_with_component(world, rule.source_component):
            value = self._get_field(world, eid, rule.source_component, rule.source_field)
            if value is None:
                continue

            if self._evaluate_condition(value, rule.operator, rule.threshold):
                if self._can_fire(eid, rule.emit_event, current_time, rule.cooldown_days):
                    events.append(SimEvent(
                        time=current_time + 1.0, priority=1,
                        event_type=rule.emit_event,
                        source=eid, target=None, payload={},
                    ))

    return events
```

### 4.5 Field Access

```python
# Component name → type mapping (built once at init from world state)
COMPONENT_MAP = {
    "Economy": Economy, "Military": Military, "Social": Social,
    "Finance": Finance, "Technology": Technology, "Climate": Climate,
    "Energy": Energy, "Demographics": Demographics, "Diplomacy": Diplomacy,
    "Regulatory": Regulatory, "Media": Media, "Corporation": Corporation,
    "HistoricalContext": HistoricalContext,
}

def _get_field(self, world, eid, component_name, field_name):
    comp_type = COMPONENT_MAP.get(component_name)
    if comp_type is None:
        return None
    comp = world.get_component(eid, comp_type)
    if comp is None:
        return None
    return getattr(comp, field_name, None)

def _set_field(self, world, eid, component_name, field_name, value):
    comp_type = COMPONENT_MAP.get(component_name)
    if comp_type is None:
        return
    comp = world.get_component(eid, comp_type)
    if comp is not None:
        setattr(comp, field_name, value)
```

## 5. Integration with Existing System

### 5.1 TickProcessor Changes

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

### 5.2 Migration Flag

Each Python cross-domain effect has a corresponding rule in the database. When the rule is `enabled=TRUE`, the Python code is skipped. This is controlled by checking:

```python
# In economics.py update_continuous, each effect becomes:
if not world.rule_engine_handles("military_spending_drags_gdp"):
    # existing Python code
    cross_domain -= world.coefficients.military_gdp_drag * ...
```

Where `rule_engine_handles` checks if a rule with that name exists and is enabled.

### 5.3 World Changes

```python
class World:
    def __init__(self, ...):
        ...
        # Initialize rule engine if database exists
        db_path = os.path.join(self.scenario.base_data, "..", "simulation.duckdb")
        if os.path.exists(db_path):
            self.rule_engine = RuleEngine(db_path)
        else:
            self.rule_engine = None
```

## 6. Database Population

### 6.1 Initial Population Script

A script reads the current Python domain code and generates corresponding SQL INSERTs:

```python
def populate_rules_db(db_path):
    """Generate the rules database from current hardcoded values."""

    con = duckdb.connect(db_path)
    # Create all tables
    con.execute(SCHEMA_SQL)

    # Cross-domain rules (25 rules from current Python code)
    rules = [
        ("military_spending_drags_gdp", "cross_domain",
         "Military", "spending_gdp_ratio", "Economy", "gdp",
         "linear_drag", 0.02, "military_gdp_drag", 0, 365, None,
         "same_entity", False,  # disabled initially
         "Dunne-Tian: excess military spending reduces GDP growth"),

        ("war_drags_gdp", "cross_domain",
         "Military", "active_conflicts", "Economy", "gdp",
         "linear_drag", 0, "war_gdp_drag", 0, 365, None,
         "same_entity", False,
         "RAND: active conflicts reduce GDP"),

        # ... all 25 cross-domain rules
    ]

    # Event rules (~30 from current handlers)
    event_rules = [
        ("sanction_imposed", "TradeRelationship", "volume",
         "shock_multiply", 0, "source_only",
         "severity", '{"light": -0.2, "moderate": -0.5, "heavy": -0.8}',
         "Sanctions reduce trade volume by severity"),

        ("pandemic", "Economy", "gdp",
         "shock_multiply", -0.05, "source_only",
         None, None, "Pandemic GDP shock on source nation"),

        # ... all event rules
    ]

    # Threshold rules (~15 from current check_thresholds)
    threshold_rules = [
        ("protest_from_unrest", "Social", "unrest_level",
         ">", 0.7, "protest", 30,
         "High unrest triggers protest event"),

        ("economic_crisis_trigger", "Economy", "unemployment",
         ">", 0.25, "economic_crisis", 30,
         "Very high unemployment triggers economic crisis"),

        # ... all threshold rules
    ]

    # Coefficients (22 from current Coefficients dataclass)
    # Read from Coefficients() defaults + SEARCH_BOUNDS

    con.close()
```

### 6.2 Seed Data File

Create `scripts/populate_rules_db.py` that generates `data/simulation.duckdb` with all current rules as disabled entries. Running migration enables them one by one.

## 7. Observability

### 7.1 Rule Impact Tracking

Every state change from a rule carries `trigger="rule:{rule_name}"` in the provenance. This enables:

```sql
-- Most impactful rules by GDP change
SELECT r.name, COUNT(*) as fires, SUM(ABS(new_value - old_value)) as total_impact
FROM provenance p JOIN rules r ON p.trigger = 'rule:' || r.name
WHERE p.field = 'gdp'
GROUP BY r.name ORDER BY total_impact DESC;
```

### 7.2 Dashboard Integration

The Streamlit dashboard gains a "Rules Explorer" tab:
- List all rules, sortable by category/impact/enabled status
- Click a rule to see its effect across nations over time
- Add/edit/disable rules through the UI
- Show which rules fired each tick

## 8. Migration Plan

| Phase | Rules Migrated | Python Code Disabled | Test |
|-------|---------------|---------------------|------|
| 0 | Build engine + schema | None | Engine parses all rules |
| 1 | 25 cross-domain | 25 if-blocks in 6 domains | Output diff < 0.1% |
| 2 | ~30 event handlers | handle_event methods | Event response matches |
| 3 | ~15 thresholds + decays | check_thresholds | Same events emitted |
| 4 | Domain internals | Entire domain files | Full regression test |

Each phase is independently shippable. Phase 0 has zero behavior change.

## 9. Implementation Order

| Step | What | Depends On | Estimate |
|------|------|-----------|----------|
| 1 | DuckDB schema + RuleEngine class with 12 templates | Nothing | 3h |
| 2 | Field access (get/set by component name + field name) | Step 1 | 1h |
| 3 | Population script (current rules → database) | Steps 1-2 | 2h |
| 4 | TickProcessor integration (rule engine alongside domains) | Steps 1-3 | 2h |
| 5 | Migration flags in domain code | Step 4 | 2h |
| 6 | Migrate 25 cross-domain rules (enable + verify) | Step 5 | 3h |
| 7 | Migrate ~30 event rules | Step 5 | 2h |
| 8 | Migrate ~15 threshold rules | Step 5 | 1h |
| 9 | Dashboard rules explorer | Steps 6-8 | 2h |
| 10 | Remove disabled Python code | Steps 6-8 verified | 1h |

## 10. Constraints

- DuckDB already installed (no new dependencies)
- Single database file at `data/simulation.duckdb`
- Rules are read-only during simulation (loaded once at start)
- Coefficients in database sync with `Coefficients` dataclass during migration
- All existing 217 tests must continue to pass throughout migration
- Dashboard rules explorer is deferred to after core migration

## 11. Testing Strategy

- **Template unit tests**: Each of 12 templates tested with known inputs/outputs
- **Rule parity tests**: For each migrated rule, run Python-only vs rule-only, assert output matches within 0.1%
- **Integration test**: Full 365-day simulation with all rules in database, compare against Python-only baseline
- **Regression test**: All 217 existing tests pass with rules engine active
- **Rule validation**: Script checks all rules reference valid component names and field names
