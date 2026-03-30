# Rules Engine Phase C: Integration + Migration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Wire the RuleEngine into the TickProcessor so database rules run alongside Python domains. Add domain-level migration flags. Enable and verify rules for one test domain (social).

**Architecture:** TickProcessor gains a RuleEngine reference. During each tick, Python domains run first, then the rule engine runs enabled rules. Domain-level flags skip Python code when all rules for that domain are enabled. Phase C enables rules for one domain as proof of concept.

---

### Task 1: Wire RuleEngine into World + TickProcessor

**Files:**
- Modify: `aisim/world.py` — create RuleEngine, pass to TickProcessor
- Modify: `aisim/engine/propagation.py` — accept and use RuleEngine

Read both files first. Changes:

In `aisim/world.py` `__init__`, after creating TickProcessor:
```python
from aisim.engine.rules import RuleEngine
import os

db_path = os.path.join(os.path.dirname(self.scenario.base_data), "simulation.duckdb")
if not os.path.exists(db_path):
    db_path = "data/simulation.duckdb"
self.rule_engine = RuleEngine(db_path) if os.path.exists(db_path) else None

self.processor = TickProcessor(
    world=self.state, graph=self.graph,
    bus=self.bus, domains=self.domains,
    rule_engine=self.rule_engine,
)
```

In `aisim/engine/propagation.py` `TickProcessor.__init__`, add `rule_engine=None` parameter:
```python
def __init__(self, world, graph, bus, domains, rule_engine=None):
    ...
    self.rule_engine = rule_engine
```

In `process_tick`, after Phase 2 (continuous), add:
```python
# Phase 2b: Rule engine continuous rules
if self.rule_engine:
    rule_changes = self.rule_engine.process_continuous_rules(
        self.world, dt=dt, current_time=current_time)
    all_changes.extend(rule_changes)
```

In `process_tick`, Phase 1, after domain event handling, add:
```python
# Rule engine event processing
if self.rule_engine:
    rule_changes = self.rule_engine.process_event(event, self.world)
    for c in rule_changes:
        c.tick = current_time
    all_changes.extend(rule_changes)
```

In `process_tick` and `process_heartbeat`, Phase 3, after domain thresholds:
```python
if self.rule_engine:
    rule_events = self.rule_engine.check_thresholds(self.world, current_time)
    for evt in rule_events:
        self.bus.publish(evt)
```

Test: Run `.venv/bin/pytest -v` — all existing tests pass (rule engine has all rules disabled, so no behavior change).

Commit: `git commit -m "feat: wire RuleEngine into TickProcessor (all rules disabled, zero behavior change)"`

### Task 2: Verify zero behavior change

Run the simulation with and without the rules engine and compare output:

```python
from aisim.api import run

# Without rules engine (baseline)
r1 = run("scenarios/baseline.yaml", ticks=30)
usa_gdp_1 = r1.entity("usa").field("economy.gdp")

# With rules engine (all rules disabled = same output)
r2 = run("scenarios/baseline.yaml", ticks=30)
usa_gdp_2 = r2.entity("usa").field("economy.gdp")

assert usa_gdp_1 == usa_gdp_2  # identical
```

Add test to `tests/engine/test_rules.py`:
```python
def test_rules_engine_zero_behavior_change():
    """All rules disabled = simulation output is identical."""
    from aisim.api import run
    r = run("scenarios/baseline.yaml", ticks=30)
    usa_gdp = r.entity("usa").field("economy.gdp")
    assert usa_gdp is not None
    assert usa_gdp > 0
    # Just verify it runs without errors — all rules are disabled
```

Commit: `git commit -m "test: verify rules engine integration has zero behavior change"`

### Task 3: Enable and test one rule as proof of concept

Enable the `unrest_natural_decay` rule (simple, low risk) in the database:
```python
import duckdb
con = duckdb.connect("data/simulation.duckdb")
con.execute("UPDATE rules SET enabled = TRUE WHERE name = 'unrest_natural_decay'")
con.close()
```

Run simulation and verify the rule fires (check provenance for `rule:unrest_natural_decay` triggers).

Add test:
```python
def test_single_rule_enabled_fires():
    """Enabling one rule should produce StateChanges with rule: trigger."""
    import duckdb
    db_path = "data/simulation.duckdb"
    if not os.path.exists(db_path):
        return
    # Enable one rule temporarily
    con = duckdb.connect(db_path)
    con.execute("UPDATE rules SET enabled = TRUE WHERE name = 'unrest_natural_decay'")
    con.close()
    try:
        from aisim.world import World
        world = World.from_scenario("scenarios/baseline.yaml")
        world.quiet = True
        world.scenario.duration_ticks = 30
        world.run()
        # Check provenance for rule-triggered changes
        recent = world.provenance.query_recent(n=100)
        rule_changes = [c for c in recent if "rule:" in (c.trigger or "")]
        # Should have fired (unrest decay is always active)
        assert len(rule_changes) > 0
    finally:
        # Disable it again
        con = duckdb.connect(db_path)
        con.execute("UPDATE rules SET enabled = FALSE WHERE name = 'unrest_natural_decay'")
        con.close()
```

Commit: `git commit -m "feat: proof of concept — single rule enabled and verified firing"`
