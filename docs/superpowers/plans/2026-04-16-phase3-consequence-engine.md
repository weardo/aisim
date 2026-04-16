# Phase 3: Consequence Engine + Multi-Hop Cascades — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a discrete event enters the simulation, traverse the Kuzu structural graph outward to discover N-hop cascade effects, let domains compute per-attribute impacts along each path, record the results as `AFFECTS` edges in Kuzu, and return a `ConsequenceMap` that both drives the simulation AND serves as an analyst-facing intelligence product.

**Architecture:** A new `ConsequenceEngine` orchestrates: (1) `GraphStore.cascade_query` does a Cypher variable-length traversal from the event's source/target; (2) a `PathClassifier` maps each returned path's edge-type sequence to the domains that should speak to it; (3) each relevant domain's new `compute_cascade_effect` method returns `AttributeEffect` records; (4) the engine applies those effects to Esper, writes `AFFECTS` edges into Kuzu, and collects triggered events (with cycle detection, chain-depth tracking, per-tick budget, min-trigger-delay safeguards). `TickProcessor.process_event` routes non-scheduled events through the engine. Scheduled events still flow through `ScheduledEventDispatcher`.

**Tech Stack:** Python 3.11+, existing Kuzu GraphStore (Phase 1), existing EventStream + dispatcher (Phase 2), existing Esper ECS, existing DuckDB rules engine.

**Spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` — Phase 3 (Section 5 "Consequence Engine").

---

## File Map

### New Files
| File | Responsibility |
|------|---------------|
| `aisim/engine/consequence_map.py` | Data classes: `AttributeEffect`, `Consequence`, `Mutation`, `TriggeredEvent`, `ConsequenceMap` + `summary()` |
| `aisim/engine/path_classifier.py` | `PathClassifier` — given a path (list of edge types), return the set of domain names that should compute effects for it |
| `aisim/engine/consequence_engine.py` | `ConsequenceEngine` — the orchestrator. Receives event, runs cascade query, calls domains, writes AFFECTS edges, returns ConsequenceMap. |
| `tests/engine/test_consequence_map.py` | Unit tests for ConsequenceMap data structures + summary computation |
| `tests/engine/test_path_classifier.py` | Unit tests for path → domain mapping |
| `tests/engine/test_consequence_engine.py` | Unit tests for the engine in isolation (with a real GraphStore + mock/real domains) |
| `tests/test_cascade_integration.py` | End-to-end: sanctions_cascade.yaml produces multi-hop AFFECTS edges in Kuzu |

### Modified Files
| File | Changes |
|------|---------|
| `aisim/engine/graph_store.py` | Add three causal edge tables to `_init_schema`: `AFFECTS` (Event→Entity), `MUTATES` (Event→Entity), `TRIGGERS` (Event→Event). Add `bulk_create_affects`, `bulk_create_mutates`, `bulk_create_triggers`, and `cascade_query` methods. |
| `aisim/engine/graph_cache.py` | Pass-through (fallback proxy already covers these; no new caching needed — causal edges are append-only, never read hot in the same tick). |
| `aisim/domains/base.py` | Add `compute_cascade_effect` to the Domain Protocol (optional — default returns `[]`). |
| `aisim/domains/economics.py` | Implement `compute_cascade_effect` for `TRADES_WITH` paths (the MVP: 1-hop and 2-hop cascade effects on trade partners). |
| `aisim/engine/propagation.py` | `TickProcessor.process_event` — for non-scheduled events, after calling domain `handle_event`, also invoke the ConsequenceEngine and merge its state-changes + triggered events into the output. |
| `aisim/world.py` | `__init__` constructs `self.consequence_engine = ConsequenceEngine(...)` and passes it to the processor. `run_to` enforces `max_chain_depth`, `min_trigger_delay`, `event_dedup_window`, and `per_tick_event_budget` when enqueueing cascade-triggered events. |

---

## Task 1: Causal edge tables + bulk writers

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_graph_store.py`:

```python
def test_causal_edge_schemas_created(store):
    """AFFECTS, MUTATES, TRIGGERS edge tables exist after init."""
    tables = store.list_tables()
    assert "AFFECTS" in tables
    assert "MUTATES" in tables
    assert "TRIGGERS" in tables


def test_bulk_create_affects(store):
    """Batch-insert AFFECTS edges from Event nodes to Entity nodes."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    eid = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    rows = [
        {"event_id": eid, "target_eid": 2,
         "impact": -0.15, "component": "Economy", "field": "gdp",
         "horizon": "immediate", "confidence": 0.9,
         "hop_depth": 0, "path_signature": "usa-[SANCTIONS]->china"},
        {"event_id": eid, "target_eid": 1,
         "impact": 0.02, "component": "Economy", "field": "gdp",
         "horizon": "medium", "confidence": 0.4,
         "hop_depth": 1, "path_signature": "usa-[SANCTIONS]->china<-[TRADES_WITH]-usa"},
    ]
    store.bulk_create_affects(rows)
    result = store._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) RETURN COUNT(a)"
    )
    assert result.get_next()[0] == 2


def test_bulk_create_mutates(store):
    """Batch-insert MUTATES edges (Event -> Entity, other end of mutated edge)."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    eid = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    rows = [
        {"event_id": eid, "target_eid": 2,
         "edge_type": "TRADES_WITH", "other_eid": 1, "field": "volume",
         "old_value": 500000000000.0, "new_value": 380000000000.0},
    ]
    store.bulk_create_mutates(rows)
    result = store._conn.execute(
        "MATCH (e:Event)-[m:MUTATES]->(x:Entity) RETURN m.edge_type, m.new_value"
    )
    row = result.get_next()
    assert row[0] == "TRADES_WITH"
    assert row[1] == 380000000000.0


def test_bulk_create_triggers(store):
    """Batch-insert TRIGGERS edges between two Event nodes."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    parent = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    child = store.create_event(
        event_type="trade_war", tick=31.0, severity="moderate",
        source_eid=2, target_eid=1, origin="cascade", payload="{}",
    )
    store.bulk_create_triggers([
        {"parent_event_id": parent, "child_event_id": child,
         "delay_ticks": 1.0, "probability": 0.6, "mechanism": "cascade"},
    ])
    result = store._conn.execute(
        "MATCH (p:Event)-[t:TRIGGERS]->(c:Event) "
        "RETURN t.probability, t.mechanism"
    )
    row = result.get_next()
    assert row[0] == 0.6
    assert row[1] == "cascade"
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "causal or affects or mutates or triggers" -v
```

Expected: FAIL — tables don't exist, methods not defined.

- [ ] **Step 3: Add causal edge tables to schema**

In `aisim/engine/graph_store.py`, inside `_init_schema`, add after the Event node table:

```python
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS AFFECTS("
            "FROM Event TO Entity, "
            "impact DOUBLE, component STRING, field STRING, "
            "horizon STRING, confidence DOUBLE, "
            "hop_depth INT16, path_signature STRING)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS MUTATES("
            "FROM Event TO Entity, "
            "edge_type STRING, other_eid INT64, field STRING, "
            "old_value DOUBLE, new_value DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS TRIGGERS("
            "FROM Event TO Event, "
            "delay_ticks DOUBLE, probability DOUBLE, mechanism STRING)"
        )
```

- [ ] **Step 4: Add bulk writer methods**

Add to `GraphStore` class:

```python
    # ------------------------------------------------------------------
    # Causal edge writers (Phase 3)
    # ------------------------------------------------------------------

    def bulk_create_affects(self, rows: list[dict]) -> None:
        """Batch-insert AFFECTS edges from Event to Entity via UNWIND.

        Each row must have keys: event_id, target_eid, impact, component,
        field, horizon, confidence, hop_depth, path_signature.
        """
        if not rows:
            return
        batch = [
            {
                "event_id": int(r["event_id"]),
                "target_eid": int(r["target_eid"]),
                "impact": float(r["impact"]),
                "component": r["component"],
                "field": r["field"],
                "horizon": r["horizon"],
                "confidence": float(r["confidence"]),
                "hop_depth": int(r["hop_depth"]),
                "path_signature": r["path_signature"],
            }
            for r in rows
        ]
        self._conn.execute(
            "UNWIND $batch AS row "
            "MATCH (e:Event), (x:Entity) "
            "WHERE e.event_id = row.event_id AND x.eid = row.target_eid "
            "CREATE (e)-[:AFFECTS {"
            "impact: row.impact, component: row.component, field: row.field, "
            "horizon: row.horizon, confidence: row.confidence, "
            "hop_depth: CAST(row.hop_depth, 'INT16'), "
            "path_signature: row.path_signature}]->(x)",
            {"batch": batch},
        )

    def bulk_create_mutates(self, rows: list[dict]) -> None:
        """Batch-insert MUTATES edges from Event to Entity.

        Each row: event_id, target_eid, edge_type, other_eid, field,
        old_value, new_value.
        """
        if not rows:
            return
        batch = [
            {
                "event_id": int(r["event_id"]),
                "target_eid": int(r["target_eid"]),
                "edge_type": r["edge_type"],
                "other_eid": int(r["other_eid"]),
                "field": r["field"],
                "old_value": float(r["old_value"]),
                "new_value": float(r["new_value"]),
            }
            for r in rows
        ]
        self._conn.execute(
            "UNWIND $batch AS row "
            "MATCH (e:Event), (x:Entity) "
            "WHERE e.event_id = row.event_id AND x.eid = row.target_eid "
            "CREATE (e)-[:MUTATES {"
            "edge_type: row.edge_type, other_eid: row.other_eid, "
            "field: row.field, "
            "old_value: row.old_value, new_value: row.new_value}]->(x)",
            {"batch": batch},
        )

    def bulk_create_triggers(self, rows: list[dict]) -> None:
        """Batch-insert TRIGGERS edges Event -> Event.

        Each row: parent_event_id, child_event_id, delay_ticks, probability,
        mechanism.
        """
        if not rows:
            return
        batch = [
            {
                "parent_event_id": int(r["parent_event_id"]),
                "child_event_id": int(r["child_event_id"]),
                "delay_ticks": float(r["delay_ticks"]),
                "probability": float(r["probability"]),
                "mechanism": r["mechanism"],
            }
            for r in rows
        ]
        self._conn.execute(
            "UNWIND $batch AS row "
            "MATCH (p:Event), (c:Event) "
            "WHERE p.event_id = row.parent_event_id "
            "AND c.event_id = row.child_event_id "
            "CREATE (p)-[:TRIGGERS {"
            "delay_ticks: row.delay_ticks, probability: row.probability, "
            "mechanism: row.mechanism}]->(c)",
            {"batch": batch},
        )
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -k "causal or affects or mutates or triggers" -v
```

Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase3): AFFECTS, MUTATES, TRIGGERS causal edge tables + bulk writers"
```

---

## Task 2: GraphStore.cascade_query

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

`cascade_query(origin_eid, max_depth, min_weight)` performs the variable-length Cypher traversal from `origin_eid` outward along any structural edge with `r.weight > min_weight`, up to `max_depth` hops. Returns a list of paths; each path is `{"affected_eid": int, "rel_types": list[str], "weights": list[float], "node_chain": list[int], "depth": int}`. Kuzu requires the max_depth bound to be an integer literal in the query string — we construct it dynamically (safe because max_depth is an int).

- [ ] **Step 1: Write failing test**

Append to `tests/engine/test_graph_store.py`:

```python
def test_cascade_query_depth_1(store_with_entities):
    """Single-hop cascade returns direct neighbors."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=1, min_weight=0.05)
    assert len(paths) == 1
    p = paths[0]
    assert p["affected_eid"] == 2
    assert p["depth"] == 1
    assert p["rel_types"] == ["TRADES_WITH"]
    assert p["weights"] == [pytest.approx(0.3)]


def test_cascade_query_depth_2(store_with_entities):
    """Two-hop cascade follows chained edges."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("TRADES_WITH", 2, 3, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.2,
        "weight": 0.2, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=2, min_weight=0.05)
    affected = {p["affected_eid"]: p for p in paths}
    assert 2 in affected and affected[2]["depth"] == 1
    assert 3 in affected and affected[3]["depth"] == 2
    assert affected[3]["rel_types"] == ["TRADES_WITH", "TRADES_WITH"]


def test_cascade_query_respects_min_weight(store_with_entities):
    """Edges below min_weight are skipped."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.01,
        "weight": 0.02, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=1, min_weight=0.05)
    assert paths == []


def test_cascade_query_empty_origin(store_with_entities):
    """An origin with no outgoing edges yields no paths."""
    paths = store_with_entities.cascade_query(
        origin_eid=1, max_depth=3, min_weight=0.0,
    )
    assert paths == []


def test_cascade_query_depth_0_returns_empty(store_with_entities):
    """max_depth=0 returns no paths (nothing to traverse)."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=0, min_weight=0.05)
    assert paths == []
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "cascade_query" -v
```

Expected: FAIL — `AttributeError: 'GraphStore' object has no attribute 'cascade_query'`.

- [ ] **Step 3: Implement cascade_query**

Add to `GraphStore` class:

```python
    def cascade_query(
        self,
        origin_eid: int,
        max_depth: int,
        min_weight: float,
    ) -> list[dict]:
        """Variable-length Cypher traversal from origin_eid outward.

        Returns one result per (affected_eid, path) pair with keys:
          - affected_eid: int            the entity at the end of the path
          - rel_types: list[str]         edge labels along the path
          - weights: list[float]         edge weights along the path
          - node_chain: list[int]        entity IDs along the path (including origin)
          - depth: int                   path length (== len(rel_types))

        Kuzu requires max_depth to be a literal integer in the query text
        (parameterized range bounds are not supported). We interpolate
        max_depth after clamping to a safe integer range.
        """
        if max_depth <= 0:
            return []
        max_depth = int(max_depth)
        # Clamp to a reasonable ceiling so a bad caller can't ask for a
        # 1000-hop traversal that would blow the stack.
        if max_depth > 10:
            max_depth = 10

        # Kuzu variable-length relationship pattern with inline filter:
        # -[rels* 1..N (r, n | WHERE r.weight > $mw)]->
        q = (
            f"MATCH path = (origin:Entity)"
            f"-[rels* 1..{max_depth} (r, n | WHERE r.weight > $mw)]->"
            f"(affected:Entity) "
            f"WHERE origin.eid = $oid "
            f"RETURN affected.eid AS affected_eid, "
            f"       rels(path) AS rel_list, "
            f"       nodes(path) AS node_list, "
            f"       length(path) AS depth"
        )
        result = self._conn.execute(q, {"oid": int(origin_eid),
                                         "mw": float(min_weight)})
        paths: list[dict] = []
        while result.has_next():
            row = result.get_next()
            affected_eid, rel_list, node_list, depth = row
            rel_types: list[str] = []
            weights: list[float] = []
            for r in rel_list:
                rel_types.append(self._extract_rel_label(r))
                weights.append(self._extract_rel_property(r, "weight", 0.0))
            node_chain: list[int] = [self._extract_node_eid(n) for n in node_list]
            paths.append({
                "affected_eid": int(affected_eid),
                "rel_types": rel_types,
                "weights": weights,
                "node_chain": node_chain,
                "depth": int(depth),
            })
        return paths

    @staticmethod
    def _extract_rel_label(rel) -> str:
        """Pull the label/type of a Kuzu relationship object returned inside
        a path. Kuzu's Python binding returns relationships as dicts with
        a '_label' (Kuzu 0.10+) or 'label' key. We probe both."""
        if isinstance(rel, dict):
            return rel.get("_label") or rel.get("label") or ""
        # Some Kuzu versions return objects with .label attribute
        return getattr(rel, "label", "") or getattr(rel, "_label", "")

    @staticmethod
    def _extract_rel_property(rel, key: str, default):
        if isinstance(rel, dict):
            return rel.get(key, default)
        return getattr(rel, key, default)

    @staticmethod
    def _extract_node_eid(node) -> int:
        if isinstance(node, dict):
            return int(node.get("eid", 0))
        return int(getattr(node, "eid", 0))
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -k "cascade_query" -v
```

Expected: 5 passed.

If the `_extract_rel_label` helper returns empty strings (because Kuzu's actual path-element representation differs from the probes), adapt by printing a sample relationship (`print(rel, type(rel), dir(rel))`) during development and use the correct accessor. This is the most likely place the plan hits a Kuzu-version surprise.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase3): GraphStore.cascade_query — variable-length N-hop Kuzu traversal"
```

---

## Task 3: ConsequenceMap data classes

**Files:**
- Create: `aisim/engine/consequence_map.py`
- Create: `tests/engine/test_consequence_map.py`

Pure data. No behavior beyond a `summary()` roll-up.

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_consequence_map.py`:

```python
from __future__ import annotations

import pytest

from aisim.engine.consequence_map import (
    AttributeEffect,
    Consequence,
    ConsequenceMap,
    Mutation,
    TriggeredEvent,
)


def test_attribute_effect_is_dataclass():
    e = AttributeEffect(
        component="Economy", field="gdp",
        delta=-0.03, horizon="medium",
    )
    assert e.component == "Economy"
    assert e.delta == pytest.approx(-0.03)


def test_consequence_map_classify_magnitude():
    m = ConsequenceMap(event_id=1, event_type="t", source="usa",
                       target="china", tick=30.0)
    m.add_consequence(Consequence(
        entity_eid=1, entity_name="usa", component="Economy", field="gdp",
        impact=-0.15, direction="decrease", horizon="immediate",
        confidence=0.9, hop_depth=0, path=[], domains_involved=["economics"],
    ))
    m.add_consequence(Consequence(
        entity_eid=2, entity_name="china", component="Economy", field="gdp",
        impact=-0.05, direction="decrease", horizon="medium",
        confidence=0.5, hop_depth=1, path=[], domains_involved=["economics"],
    ))
    m.add_consequence(Consequence(
        entity_eid=3, entity_name="russia", component="Social",
        field="stability_index", impact=0.01, direction="increase",
        horizon="long", confidence=0.25, hop_depth=2, path=[],
        domains_involved=["social"],
    ))
    s = m.summary()
    assert s["total_entities_affected"] == 3
    assert s["by_horizon"] == {"immediate": 1, "medium": 1, "long": 1}
    # Major: >0.10, Moderate: >0.03 and <=0.10, Minor: <=0.03
    assert s["by_magnitude"] == {"major": 1, "moderate": 1, "minor": 1}
    assert s["by_domain"] == {"economics": 2, "social": 1}
    # most_affected sorted by abs(impact) descending
    assert s["most_affected"][0]["entity_name"] == "usa"
    assert s["most_affected"][0]["impact"] == pytest.approx(-0.15)


def test_consequence_map_empty_summary():
    m = ConsequenceMap(event_id=0, event_type="t", source="x",
                       target=None, tick=0.0)
    s = m.summary()
    assert s["total_entities_affected"] == 0
    assert s["by_horizon"] == {"immediate": 0, "medium": 0, "long": 0}
    assert s["by_magnitude"] == {"major": 0, "moderate": 0, "minor": 0}
    assert s["by_domain"] == {}
    assert s["most_affected"] == []


def test_consequence_map_mutations_and_triggered():
    m = ConsequenceMap(event_id=1, event_type="t", source="x",
                       target=None, tick=0.0)
    m.add_mutation(Mutation(
        edge_type="TRADES_WITH", source_eid=1, target_eid=2,
        field="volume", old_value=500.0, new_value=380.0,
    ))
    m.add_triggered(TriggeredEvent(
        event_type="supply_chain_disruption",
        source_eid=2, target_eid=None,
        delay_ticks=5.0, probability=0.7, mechanism="cascade",
        payload={"sector": "tech"},
    ))
    assert len(m.structural_mutations) == 1
    assert len(m.triggered_events) == 1
    assert m.structural_mutations[0].new_value == 380.0
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_consequence_map.py -v
```

Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement ConsequenceMap**

Create `aisim/engine/consequence_map.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AttributeEffect:
    """A per-attribute impact returned by a domain's compute_cascade_effect.

    Used internally by the ConsequenceEngine to represent what a domain
    thinks should happen to one attribute of one entity for one path.
    """
    component: str
    field: str
    delta: float
    horizon: str  # "immediate" | "medium" | "long"


@dataclass
class Consequence:
    """One entry in a ConsequenceMap — an observed effect on one attribute
    of one entity. Carries enough metadata for both the simulation
    (to apply the effect) and the analyst (to understand it).
    """
    entity_eid: int
    entity_name: str
    component: str
    field: str
    impact: float
    direction: str  # "increase" | "decrease"
    horizon: str  # "immediate" | "medium" | "long"
    confidence: float
    hop_depth: int
    path: list[str]  # serialized causal chain
    domains_involved: list[str]


@dataclass
class Mutation:
    """A structural-graph edge that was modified by the event's direct
    effect (not a cascade-discovered effect). Populated by handle_event
    instrumentation — Phase 3 only reads these; domains can create them.
    """
    edge_type: str
    source_eid: int
    target_eid: int
    field: str
    old_value: float
    new_value: float


@dataclass
class TriggeredEvent:
    """A cascade-generated event that the ConsequenceEngine wants the
    EventStream to process later.
    """
    event_type: str
    source_eid: int
    target_eid: int | None
    delay_ticks: float
    probability: float
    mechanism: str  # "threshold" | "cascade" | "structural"
    payload: dict


_MAJOR_THRESHOLD = 0.10
_MINOR_THRESHOLD = 0.03


def _classify_magnitude(impact: float) -> str:
    a = abs(impact)
    if a > _MAJOR_THRESHOLD:
        return "major"
    if a > _MINOR_THRESHOLD:
        return "moderate"
    return "minor"


@dataclass
class ConsequenceMap:
    """Dual-purpose output of ConsequenceEngine.process.

    Used both by the simulation main loop (apply consequences to state,
    enqueue triggered events) and by the analyst-facing API (return as
    JSON to show what an event caused).
    """
    event_id: int
    event_type: str
    source: str
    target: str | None
    tick: float

    consequences: list[Consequence] = field(default_factory=list)
    structural_mutations: list[Mutation] = field(default_factory=list)
    triggered_events: list[TriggeredEvent] = field(default_factory=list)

    def add_consequence(self, c: Consequence) -> None:
        self.consequences.append(c)

    def add_mutation(self, m: Mutation) -> None:
        self.structural_mutations.append(m)

    def add_triggered(self, t: TriggeredEvent) -> None:
        self.triggered_events.append(t)

    def summary(self) -> dict[str, Any]:
        by_horizon = {"immediate": 0, "medium": 0, "long": 0}
        by_magnitude = {"major": 0, "moderate": 0, "minor": 0}
        by_domain: dict[str, int] = {}
        for c in self.consequences:
            if c.horizon in by_horizon:
                by_horizon[c.horizon] += 1
            by_magnitude[_classify_magnitude(c.impact)] += 1
            for d in c.domains_involved:
                by_domain[d] = by_domain.get(d, 0) + 1
        most_affected = sorted(
            (
                {
                    "entity_name": c.entity_name,
                    "component": c.component,
                    "field": c.field,
                    "impact": c.impact,
                }
                for c in self.consequences
            ),
            key=lambda r: abs(r["impact"]),
            reverse=True,
        )[:5]
        return {
            "total_entities_affected": len(self.consequences),
            "by_horizon": by_horizon,
            "by_magnitude": by_magnitude,
            "by_domain": by_domain,
            "most_affected": most_affected,
        }
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_consequence_map.py -v
```

Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/consequence_map.py tests/engine/test_consequence_map.py
git commit -m "feat(phase3): ConsequenceMap data classes + summary() classification"
```

---

## Task 4: PathClassifier — edge types → domain names

**Files:**
- Create: `aisim/engine/path_classifier.py`
- Create: `tests/engine/test_path_classifier.py`

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_path_classifier.py`:

```python
from __future__ import annotations

from aisim.engine.path_classifier import PathClassifier


def test_single_trades_with_routes_to_economics_and_finance():
    pc = PathClassifier()
    assert pc.domains_for(["TRADES_WITH"]) == {"economics", "finance"}


def test_allied_with_routes_to_geopolitics_and_military():
    pc = PathClassifier()
    assert pc.domains_for(["ALLIED_WITH"]) == {"geopolitics", "military"}


def test_sanctions_routes_to_economics_finance_technology():
    pc = PathClassifier()
    assert pc.domains_for(["SANCTIONS"]) == {
        "economics", "finance", "technology",
    }


def test_mixed_path_is_union():
    pc = PathClassifier()
    assert pc.domains_for(["TRADES_WITH", "SUPPLIES"]) == {
        "economics", "finance", "energy", "technology",
    }


def test_unknown_edge_type_yields_empty():
    pc = PathClassifier()
    assert pc.domains_for(["UNKNOWN_EDGE"]) == set()


def test_empty_path_yields_empty():
    pc = PathClassifier()
    assert pc.domains_for([]) == set()
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_path_classifier.py -v
```

Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement PathClassifier**

Create `aisim/engine/path_classifier.py`:

```python
from __future__ import annotations


# Edge type → set of domain names that should be consulted.
# Sourced from Phase 3 spec Section 5, "DomainEffectResolver interface".
_EDGE_TO_DOMAINS: dict[str, frozenset[str]] = {
    "TRADES_WITH":   frozenset({"economics", "finance"}),
    "ALLIED_WITH":   frozenset({"geopolitics", "military"}),
    "SUPPLIES":      frozenset({"energy", "technology", "economics"}),
    "RIVALS":        frozenset({"geopolitics", "military", "social"}),
    "SANCTIONS":     frozenset({"economics", "finance", "technology"}),
    "CULTURAL_TIES": frozenset({"social", "media"}),
    "INFLUENCES":    frozenset({"social", "media", "geopolitics"}),
    "BORDERS":       frozenset({"geopolitics", "military", "climate"}),
}


class PathClassifier:
    """Map a sequence of edge types (a cascade path) to the set of
    domain names that should compute effects for it.

    Mixed paths get the union of each edge type's domain set. Unknown
    edge types contribute no domains. An empty path yields an empty set.
    """

    def domains_for(self, edge_types: list[str]) -> set[str]:
        result: set[str] = set()
        for edge_type in edge_types:
            result.update(_EDGE_TO_DOMAINS.get(edge_type, frozenset()))
        return result
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_path_classifier.py -v
```

Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/path_classifier.py tests/engine/test_path_classifier.py
git commit -m "feat(phase3): PathClassifier maps edge-type sequences to relevant domains"
```

---

## Task 5: EconomicsDomain.compute_cascade_effect

**Files:**
- Modify: `aisim/domains/base.py`
- Modify: `aisim/domains/economics.py`
- Modify: `tests/domains/test_economics.py`

MVP scope: EconomicsDomain is the only domain that implements `compute_cascade_effect` for real. Other domains inherit a default no-op. The MVP handles `TRADES_WITH`-only paths — for each hop the effect is a dampened GDP impact proportional to `attenuation` (product of weights along the path).

- [ ] **Step 1: Update the Domain protocol**

In `aisim/domains/base.py`, add a default-`[]` method signature to the Protocol:

```python
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from aisim.engine.consequence_map import AttributeEffect
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph_store import GraphStore


class Domain(Protocol):
    name: str
    owns: list[type]
    reads: list[type]
    heartbeat_interval: float

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]: ...
    def update_continuous(self, world: WorldState, dt: float, graph: GraphStore) -> list[StateChange]: ...
    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]: ...

    def compute_cascade_effect(
        self,
        entity_eid: int,
        path: list[tuple[str, dict]],
        attenuation: float,
        event: SimEvent,
        world: WorldState,
    ) -> list[AttributeEffect]:
        """Return per-attribute effects for `entity_eid` reached via `path`.

        Default: empty list. Domains that want to participate in cascade
        analysis override this.
        """
        ...
```

- [ ] **Step 2: Write failing test for EconomicsDomain**

Append to `tests/domains/test_economics.py`:

```python
def test_economics_compute_cascade_effect_trades_with_depth_1():
    """A 1-hop TRADES_WITH path returns an Economy.gdp AttributeEffect."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario",
    )
    effects = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3, "volume": 30e9})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    # At least one Economy.gdp effect; sign is negative (sanction dampens partner)
    gdp_effects = [e for e in effects
                   if e.component == "Economy" and e.field == "gdp"]
    assert len(gdp_effects) >= 1
    assert gdp_effects[0].delta < 0
    assert gdp_effects[0].horizon in {"immediate", "medium", "long"}


def test_economics_compute_cascade_effect_depth_2_attenuates():
    """A 2-hop path produces a smaller effect than a 1-hop."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario",
    )
    shallow = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    deep = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3}),
              ("TRADES_WITH", {"weight": 0.3})],
        attenuation=0.09,  # 0.3 * 0.3
        event=event,
        world=ws,
    )
    shallow_gdp = abs(next(e for e in shallow
                           if e.component == "Economy" and e.field == "gdp").delta)
    deep_gdp = abs(next(e for e in deep
                        if e.component == "Economy" and e.field == "gdp").delta)
    assert deep_gdp < shallow_gdp


def test_economics_compute_cascade_effect_non_trades_path_is_noop():
    """A path without TRADES_WITH returns no economics effects."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, _, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="alliance_formed",
        source=0, target=None, payload={}, caused_by=[], origin="scenario",
    )
    effects = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("CULTURAL_TIES", {"weight": 0.3})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    assert effects == []
```

- [ ] **Step 3: Run tests (they fail)**

```bash
pytest tests/domains/test_economics.py -k "compute_cascade" -v
```

Expected: FAIL — `AttributeError: 'EconomicsDomain' object has no attribute 'compute_cascade_effect'`.

- [ ] **Step 4: Implement compute_cascade_effect on EconomicsDomain**

In `aisim/domains/economics.py`, add this method to the class (anywhere after `handle_event`):

```python
    def compute_cascade_effect(
        self,
        entity_eid: int,
        path: list[tuple[str, dict]],
        attenuation: float,
        event: "SimEvent",
        world: "WorldState",
    ) -> list["AttributeEffect"]:
        """Compute cascade effects for an entity reached via `path`.

        MVP: handles TRADES_WITH-only paths for sanction-like and
        trade_war-like events. Produces a negative Economy.gdp effect
        proportional to attenuation × severity. Returns [] for paths that
        don't contain TRADES_WITH.
        """
        from aisim.engine.consequence_map import AttributeEffect

        edge_types = [et for et, _ in path]
        if "TRADES_WITH" not in edge_types:
            return []

        # Only economic-shock events trigger economics cascades for now.
        shock_events = {"sanction_imposed", "trade_war", "tariff_imposed",
                        "trade_deal_signed"}
        if event.event_type not in shock_events:
            return []

        severity_map = {"light": -0.02, "moderate": -0.05, "heavy": -0.10}
        severity = event.payload.get("severity", "moderate")
        base = severity_map.get(severity, -0.05)
        if event.event_type == "trade_deal_signed":
            base = abs(base) * 0.3  # cooperation: positive, half magnitude

        depth = len(path)
        horizon = "immediate" if depth <= 1 else "medium" if depth == 2 else "long"

        econ = world.get_component(entity_eid, Economy)
        if econ is None:
            return []

        delta_gdp = base * attenuation
        return [
            AttributeEffect(
                component="Economy", field="gdp",
                delta=delta_gdp, horizon=horizon,
            ),
        ]
```

The existing imports at the top of `economics.py` already include `Economy` and the usual modules. If `SimEvent` / `WorldState` aren't already imported for type hints, they're available under `TYPE_CHECKING` — adapt string-quoted hints if needed.

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/domains/test_economics.py -k "compute_cascade" -v
```

Expected: 3 passed. If the existing economics tests still pass (the old `test_handle_sanction_reduces_trade_volume` etc.), the full domain suite is green.

- [ ] **Step 6: Commit**

```bash
git add aisim/domains/base.py aisim/domains/economics.py tests/domains/test_economics.py
git commit -m "feat(phase3): EconomicsDomain.compute_cascade_effect for TRADES_WITH paths"
```

---

## Task 6: ConsequenceEngine orchestrator

**Files:**
- Create: `aisim/engine/consequence_engine.py`
- Create: `tests/engine/test_consequence_engine.py`

The engine's `process(event, graph, world, event_id)` is the single entrypoint:

1. Build a ConsequenceMap shell seeded from the event.
2. Run `graph.cascade_query(origin=event.target or event.source, max_depth, min_weight)`.
3. Group paths by their `affected_eid`. For each entity, apply cycle-detection rules (below).
4. For each path reaching an entity:
   - Use `PathClassifier.domains_for(edge_types)` to pick relevant domains.
   - For each domain, call `compute_cascade_effect(entity_eid, path_as_tuples, attenuation, event, world)`.
   - Aggregate effects: if two paths to the same `(entity, component.field)` disagree, the larger-magnitude wins; smaller is recorded but not applied.
5. Apply surviving effects to Esper components.
6. Write AFFECTS edges to Kuzu in one bulk call.
7. Return the ConsequenceMap.

**IMPORTANT:** cascade-triggered events are NOT populated in Phase 3 MVP. Phase 6 (evolution loop) adds the prediction-matcher logic that creates them. Keep `triggered_events` empty for now.

- [ ] **Step 1: Write failing integration-style test**

Create `tests/engine/test_consequence_engine.py`:

```python
from __future__ import annotations

import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.domains.economics import EconomicsDomain
from aisim.engine.consequence_engine import ConsequenceEngine
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def setup():
    ws = WorldState()
    usa = ws.create_entity(Economy(
        gdp=25e12, inflation=0.03, unemployment=0.04,
        trade_balance=-500e9, debt_to_gdp=1.2,
    ))
    russia = ws.create_entity(Economy(
        gdp=1.9e12, inflation=0.06, unemployment=0.05,
        trade_balance=100e9, debt_to_gdp=0.2,
    ))
    china = ws.create_entity(Economy(
        gdp=18e12, inflation=0.02, unemployment=0.03,
        trade_balance=600e9, debt_to_gdp=0.7,
    ))
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_cons_test_"))
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    graph.add_entity(china, "china", "nation")
    # usa -> russia (depth 1 from event.target=russia, this edge points out)
    # We want russia -> china so the cascade from origin=russia reaches china.
    graph.add_edge("TRADES_WITH", russia, china, {
        "volume": 100e9, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    return ws, graph, usa, russia, china


def test_consequence_engine_produces_cascade_effects(setup):
    ws, graph, usa, russia, china = setup
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    # Pre-persist an Event node so AFFECTS edges have a FROM endpoint.
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    # Russia is hit directly via handle_event (not this engine's concern),
    # but China should appear via the 1-hop cascade from russia.
    assert cmap.event_type == "sanction_imposed"
    affected_names = {c.entity_name for c in cmap.consequences}
    assert "china" in affected_names
    # Verify AFFECTS edge exists in Kuzu
    result = graph._conn.execute(
        "MATCH (e:Event {event_id: $eid})-[a:AFFECTS]->(x:Entity) "
        "RETURN x.name, a.hop_depth, a.component, a.field",
        {"eid": ev_id},
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    names = {r[0] for r in rows}
    assert "china" in names


def test_consequence_engine_empty_cascade_returns_empty_map(setup):
    """No edges out of the target → no cascade consequences."""
    ws, graph, usa, russia, china = setup
    # Remove the russia→china edge
    graph.remove_edge("TRADES_WITH", russia, china)
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    assert cmap.consequences == []


def test_consequence_engine_cycle_collision_stronger_wins(setup):
    """Two paths to the same (entity, attr) — larger magnitude survives."""
    ws, graph, usa, russia, china = setup
    # Add a second route: russia -> usa -> china (so china is reached
    # via two distinct 2-hop paths)
    graph.add_edge("TRADES_WITH", russia, usa, {
        "volume": 50e9, "tariff_rate": 0.0, "dependency_score": 0.2,
        "weight": 0.2, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    graph.add_edge("TRADES_WITH", usa, china, {
        "volume": 400e9, "tariff_rate": 0.0, "dependency_score": 0.5,
        "weight": 0.5, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    # China has at most one Consequence per (component, field) — the
    # stronger of the two paths' effects.
    china_gdp = [c for c in cmap.consequences
                 if c.entity_name == "china"
                 and c.component == "Economy" and c.field == "gdp"]
    assert len(china_gdp) == 1
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_consequence_engine.py -v
```

Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement ConsequenceEngine**

Create `aisim/engine/consequence_engine.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from operator import mul
from typing import Callable, TYPE_CHECKING

from aisim.engine.consequence_map import (
    AttributeEffect,
    Consequence,
    ConsequenceMap,
)
from aisim.engine.path_classifier import PathClassifier

if TYPE_CHECKING:
    from aisim.domains.base import Domain
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.engine.graph_store import GraphStore


def _classify_horizon(hop_depth: int) -> str:
    if hop_depth <= 1:
        return "immediate"
    if hop_depth == 2:
        return "medium"
    return "long"


def _base_confidence(hop_depth: int) -> float:
    """Prior confidence before path-weight attenuation."""
    # hop 0-1 → 0.9, hop 2 → 0.6, hop 3 → 0.4, hop 4+ → 0.25
    return {0: 0.9, 1: 0.9, 2: 0.6, 3: 0.4}.get(hop_depth, 0.25)


def _path_signature(node_chain: list[int], rel_types: list[str],
                    name_of: Callable[[int], str]) -> str:
    """Serialize a path as 'usa-[TRADES_WITH]->china-[SUPPLIES]->japan'."""
    if not node_chain:
        return ""
    parts = [name_of(node_chain[0])]
    for i, rt in enumerate(rel_types):
        parts.append(f"-[{rt}]->")
        if i + 1 < len(node_chain):
            parts.append(name_of(node_chain[i + 1]))
    return "".join(parts)


class ConsequenceEngine:
    """Orchestrates multi-hop cascade discovery for a discrete event.

    Responsibilities:
      1. Cascade traversal via GraphStore.cascade_query.
      2. Delegate per-attribute effect computation to domains via their
         compute_cascade_effect method.
      3. Apply surviving effects to Esper ECS.
      4. Write AFFECTS edges into Kuzu.
      5. Return a ConsequenceMap suitable for both the main simulation
         loop and an analyst-facing API.

    Not responsible for: scheduled events (those go through
    ScheduledEventDispatcher); direct handle_event mutations (those run
    before the engine — the engine only discovers cascade downstream of
    whatever handle_event already set up).
    """

    def __init__(
        self,
        domains: list["Domain"],
        entity_name_lookup: Callable[[int], str],
        max_depth: int = 5,
        min_weight: float = 0.05,
        confidence_floor: float = 0.01,
    ) -> None:
        self._domains_by_name: dict[str, "Domain"] = {d.name: d for d in domains}
        self._name_of = entity_name_lookup
        self._classifier = PathClassifier()
        self.max_depth = max_depth
        self.min_weight = min_weight
        self.confidence_floor = confidence_floor

    def process(
        self,
        event: "SimEvent",
        graph: "GraphStore",
        world: "WorldState",
    ) -> ConsequenceMap:
        source_name = self._name_of(event.source) if event.source else ""
        target_name = self._name_of(event.target) if event.target else None
        cmap = ConsequenceMap(
            event_id=event.event_id or 0,
            event_type=event.event_type,
            source=source_name,
            target=target_name,
            tick=event.time,
        )
        if event.event_id is None:
            # Without a persisted Event node we can't write AFFECTS edges.
            return cmap

        origin_eid = event.target if event.target is not None else event.source
        if origin_eid is None:
            return cmap

        paths = graph.cascade_query(
            origin_eid=origin_eid,
            max_depth=self.max_depth,
            min_weight=self.min_weight,
        )

        # Collect per-(entity, component, field) candidates. When multiple
        # paths target the same slot, the strongest-magnitude survives.
        best: dict[tuple[int, str, str], Consequence] = {}

        for p in paths:
            affected_eid = p["affected_eid"]
            rel_types = p["rel_types"]
            weights = p["weights"]
            depth = p["depth"]
            if not weights:
                continue
            attenuation = reduce(mul, weights, 1.0)
            base_conf = _base_confidence(depth)
            confidence = base_conf * attenuation
            if confidence < self.confidence_floor:
                continue
            domain_names = self._classifier.domains_for(rel_types)
            if not domain_names:
                continue
            path_as_tuples = [
                (rt, {"weight": w}) for rt, w in zip(rel_types, weights)
            ]
            signature = _path_signature(p["node_chain"], rel_types, self._name_of)

            for dname in domain_names:
                domain = self._domains_by_name.get(dname)
                if domain is None:
                    continue
                try:
                    effects = domain.compute_cascade_effect(
                        entity_eid=affected_eid,
                        path=path_as_tuples,
                        attenuation=attenuation,
                        event=event,
                        world=world,
                    )
                except AttributeError:
                    # Domain didn't implement the method — treat as no-op.
                    effects = []
                for eff in effects:
                    cand = Consequence(
                        entity_eid=affected_eid,
                        entity_name=self._name_of(affected_eid),
                        component=eff.component,
                        field=eff.field,
                        impact=eff.delta,
                        direction="increase" if eff.delta > 0 else "decrease",
                        horizon=eff.horizon or _classify_horizon(depth),
                        confidence=confidence,
                        hop_depth=depth,
                        path=[signature],
                        domains_involved=[dname],
                    )
                    key = (affected_eid, eff.component, eff.field)
                    incumbent = best.get(key)
                    if incumbent is None or abs(cand.impact) > abs(incumbent.impact):
                        best[key] = cand

        # Apply consequences to Esper state + buffer AFFECTS edge rows.
        affects_rows: list[dict] = []
        for c in best.values():
            cmap.add_consequence(c)
            self._apply_to_esper(world, c)
            affects_rows.append({
                "event_id": event.event_id,
                "target_eid": c.entity_eid,
                "impact": c.impact,
                "component": c.component,
                "field": c.field,
                "horizon": c.horizon,
                "confidence": c.confidence,
                "hop_depth": c.hop_depth,
                "path_signature": c.path[0] if c.path else "",
            })
        if affects_rows:
            graph.bulk_create_affects(affects_rows)
        return cmap

    @staticmethod
    def _apply_to_esper(world: "WorldState", c: Consequence) -> None:
        """Apply an attribute delta to an Esper component. GDP etc. are
        stored as floats, so the delta is interpreted as a fractional
        change (delta=-0.05 means -5%)."""
        # Map component name → component type. Kept minimal (MVP covers
        # Economy only). Extend when more domains participate.
        from aisim.components.economy import Economy
        type_map = {"Economy": Economy}
        comp_type = type_map.get(c.component)
        if comp_type is None:
            return
        comp = world.get_component(c.entity_eid, comp_type)
        if comp is None:
            return
        current = getattr(comp, c.field, None)
        if current is None or not isinstance(current, (int, float)):
            return
        setattr(comp, c.field, current * (1.0 + c.impact))
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_consequence_engine.py -v
```

Expected: 3 passed.

If `cascade_query` returns empty paths for the fixture because Kuzu can't resolve the variable-length traversal exactly as written, verify by running a small inline query (`python -c "..."`) and adjust the `_extract_rel_*` helpers in Task 2. The plan assumes Kuzu 0.10+ — older versions may not support inline filter predicates in variable-length patterns.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/consequence_engine.py tests/engine/test_consequence_engine.py
git commit -m "feat(phase3): ConsequenceEngine — cascade orchestration + AFFECTS edge writer"
```

---

## Task 7: Wire ConsequenceEngine into TickProcessor + World

**Files:**
- Modify: `aisim/engine/propagation.py`
- Modify: `aisim/world.py`
- Modify: `tests/engine/test_propagation.py`

For non-scheduled events, after existing domain `handle_event` dispatch, invoke the ConsequenceEngine and add its consequences to the processor's returned state-changes. Respect `max_chain_depth` at the event-stream level (World re-enqueues with `chain_depth + 1` only up to the cap).

- [ ] **Step 1: Expose ConsequenceEngine to TickProcessor**

In `aisim/engine/propagation.py`, change `TickProcessor.__init__` to accept an optional engine:

```python
    def __init__(
        self,
        world: WorldState,
        graph: GraphStore,
        bus: EventBus,
        domains: list[Domain],
        consequence_engine=None,
    ) -> None:
        self.world = world
        self.graph = graph
        self.bus = bus
        self.domains = domains
        self._last_solved: dict[int, float] = {}
        self._last_domain_solve: dict[str, float] = {}
        self.rule_engine = None
        self._last_rules_tick: float = -1.0
        self.consequence_engine = consequence_engine
```

- [ ] **Step 2: Extend process_event to call the engine**

In `process_event` (the one added in Phase 2), after the existing discrete-event handling block but before the bounds/threshold phase, add:

```python
        # Run cascade discovery for non-scheduled events that have been
        # persisted as an Event node (event.event_id set by World before
        # calling process_event).
        if (
            self.consequence_engine is not None
            and event.origin != "scheduled"
            and event.event_id is not None
        ):
            cmap = self.consequence_engine.process(
                event=event, graph=graph_view, world=self.world,
            )
            for c in cmap.consequences:
                # Emit StateChange records for audit. The engine already
                # applied the effect to Esper; this is for the provenance
                # store.
                from aisim.engine.event_bus import StateChange
                all_changes.append(StateChange(
                    tick=current_time,
                    entity_id=c.entity_eid,
                    component=c.component,
                    field=c.field,
                    old_value=None,
                    new_value=c.impact,
                    domain=",".join(c.domains_involved),
                    trigger=f"cascade:depth={c.hop_depth}:conf={c.confidence:.2f}",
                    caused_by=[str(event.event_id)],
                ))
```

`graph_view` is the `GraphCache` passed to `process_event` — `GraphCache` proxies missing methods to the underlying `GraphStore`, so `cascade_query` and `bulk_create_affects` fall through correctly.

- [ ] **Step 3: Construct ConsequenceEngine in World**

In `aisim/world.py`, after `self.dispatcher = ScheduledEventDispatcher(self.domains)` and after all registries are populated, add:

```python
        from aisim.engine.consequence_engine import ConsequenceEngine

        def _name_of(eid: int) -> str:
            try:
                return self.registry.name_of(eid)
            except Exception:
                return "?"

        self.consequence_engine = ConsequenceEngine(
            domains=self.domains,
            entity_name_lookup=_name_of,
            max_depth=5,
            min_weight=0.05,
            confidence_floor=0.01,
        )
```

And update the `TickProcessor` construction to pass it:

```python
        self.processor = TickProcessor(
            world=self.state,
            graph=self.graph,
            bus=self.bus,
            domains=self.domains,
            consequence_engine=self.consequence_engine,
        )
```

- [ ] **Step 4: Make run_to persist events BEFORE dispatch (so event_id is set)**

Currently `run_to` buffers events for batched persistence and dispatches to the processor with `event.event_id = None`. That means the ConsequenceEngine's `event.event_id is None` guard fires and skips cascade discovery.

Fix: flush (or directly persist) the event BEFORE calling `processor.process_event`, so `event.event_id` is set.

Rewrite `run_to` in `aisim/world.py`:

```python
    def run_to(self, until_tick: float) -> None:
        from aisim.engine.graph_cache import GraphCache

        while self.stream.peek() <= until_tick:
            event = self.stream.next()
            if event is None:
                break

            # Persist the Event node FIRST so downstream cascade writes
            # have an FROM endpoint. One query per event; acceptable — the
            # buffered-batch optimization is preserved for scheduled events
            # that don't cascade.
            if event.origin != "scheduled":
                event.event_id = self.graph.create_event(
                    event_type=event.event_type,
                    tick=float(event.time),
                    severity=str(event.payload.get("severity", "")),
                    source_eid=int(event.source) if event.source else 0,
                    target_eid=event.target,
                    origin=event.origin,
                    payload=self._serialize_payload(event.payload),
                )
            else:
                # Scheduled events still go through the batched path.
                self._event_persist_buffer.append({
                    "event_type": event.event_type,
                    "tick": float(event.time),
                    "severity": str(event.payload.get("severity", "")),
                    "source_eid": int(event.source) if event.source else 0,
                    "target_eid": event.target,
                    "origin": event.origin,
                    "payload": self._serialize_payload(event.payload),
                })
                if len(self._event_persist_buffer) >= self._event_persist_flush_threshold:
                    self._flush_event_buffer()

            graph_view = GraphCache(self.graph)
            changes = self.processor.process_event(
                event=event,
                graph_view=graph_view,
                dispatcher=self.dispatcher,
                current_time=event.time,
            )
            self._record_analysis(changes, current_time=event.time)
            # Drain triggered events (Phase 2 drain-and-drop preserved;
            # Phase 6 will route them somewhere useful).
            self.processor.take_pending_triggered()

            if self._recorder is not None:
                self._recorder.record(event.time, self.state, self.registry)

        self._flush_event_buffer()
```

- [ ] **Step 5: Write failing test that exercises the full path**

Append to `tests/engine/test_propagation.py`:

```python
def test_process_event_runs_consequence_engine_for_discrete_events():
    """A discrete event with event_id produces cascade-driven StateChanges."""
    import tempfile
    from aisim.engine.consequence_engine import ConsequenceEngine
    from aisim.engine.graph_cache import GraphCache

    ws, graph, bus, domain, usa, russia = _make_test_world()
    # Add a third nation + chained edge so cascade has somewhere to go
    from aisim.components.economy import Economy
    china = ws.create_entity(Economy(
        gdp=18e12, inflation=0.02, unemployment=0.03,
        trade_balance=600e9, debt_to_gdp=0.7,
    ))
    graph.add_entity(china, "china", "nation")
    graph.add_edge("TRADES_WITH", russia, china, {
        "volume": 100e9, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[domain],
        entity_name_lookup=lambda e: name_of.get(e, "?"),
    )
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain],
                          consequence_engine=engine)
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    changes = proc.process_event(event, GraphCache(graph),
                                  ScheduledEventDispatcher([domain]),
                                  current_time=30.0)
    cascade_changes = [c for c in changes if c.trigger.startswith("cascade:")]
    assert len(cascade_changes) >= 1
```

Run the test to confirm it fails initially (if you wrote implementation after the test). Then run again after the implementation is in place.

- [ ] **Step 6: Run the full suite**

```bash
pytest --tb=short -q
```

Expected: all existing tests still pass, plus the new integration test for consequence-engine wiring.

- [ ] **Step 7: Commit**

```bash
git add aisim/engine/propagation.py aisim/world.py tests/engine/test_propagation.py
git commit -m "feat(phase3): wire ConsequenceEngine into TickProcessor + World"
```

---

## Task 8: End-to-end cascade integration test

**Files:**
- Create: `tests/test_cascade_integration.py`

- [ ] **Step 1: Write the test**

Create `tests/test_cascade_integration.py`:

```python
from __future__ import annotations

from aisim.world import World


def test_sanctions_cascade_produces_multi_hop_affects_edges():
    """Running sanctions_cascade.yaml leaves AFFECTS edges with
    hop_depth > 0 in Kuzu (the cascade actually discovered something
    beyond the direct target)."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 100  # enough to fire all sanctions
    w.run()

    # At least one AFFECTS edge with hop_depth >= 1 must exist
    result = w.graph._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
        "WHERE a.hop_depth >= 1 "
        "RETURN COUNT(a)"
    )
    n = result.get_next()[0]
    assert n >= 1, (
        f"Expected at least one multi-hop AFFECTS edge, got {n}. "
        "ConsequenceEngine may not be wired to the main loop."
    )

    # Russia (direct target) should have at least one AFFECTS edge
    # writable — but we pivot on a downstream entity to prove cascade:
    # find any nation that was reached via TRADES_WITH propagation.
    result = w.graph._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
        "WHERE a.hop_depth >= 1 AND a.component = 'Economy' "
        "RETURN DISTINCT x.name"
    )
    affected_downstream = []
    while result.has_next():
        affected_downstream.append(result.get_next()[0])
    assert len(affected_downstream) >= 1, (
        f"Cascade did not reach downstream trade partners; "
        f"affected_downstream={affected_downstream}"
    )
    w.cleanup()


def test_consequence_map_summary_has_by_horizon_and_magnitude():
    """Run a short scenario and inspect AFFECTS-derived horizon buckets."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 60
    w.run()

    result = w.graph._conn.execute(
        "MATCH ()-[a:AFFECTS]->() RETURN a.horizon, COUNT(a)"
    )
    by_horizon = {}
    while result.has_next():
        row = result.get_next()
        by_horizon[row[0]] = row[1]
    # At least one horizon bucket populated
    assert any(v > 0 for v in by_horizon.values())
    w.cleanup()
```

- [ ] **Step 2: Run the test (it fails if Task 7 wasn't completed)**

```bash
pytest tests/test_cascade_integration.py -v
```

Expected: PASS, assuming Task 7 was completed correctly. If the first assertion fails with `n == 0`, the cascade engine isn't firing — debug Task 7's wiring.

- [ ] **Step 3: Commit**

```bash
git add tests/test_cascade_integration.py
git commit -m "test(phase3): sanctions_cascade.yaml produces multi-hop AFFECTS edges"
```

---

## Task 9: Integration validation + merge checks

**Files:**
- No new files. Verification only.

- [ ] **Step 1: Run full test suite**

```bash
pytest --tb=short -q
```

Expected: 299 tests from Phase 2 + 4 new graph_store causal edge tests + 5 cascade_query tests + 4 ConsequenceMap tests + 6 PathClassifier tests + 3 EconomicsDomain cascade tests + 3 ConsequenceEngine tests + 1 propagation cascade test + 2 cascade integration tests = 326 passed.

- [ ] **Step 2: Run each of the three scenarios end-to-end**

```bash
python -c "
from aisim.api import run
for path in ['scenarios/baseline.yaml', 'scenarios/sanctions_cascade.yaml',
             'scenarios/taiwan_crisis.yaml']:
    r = run(path)
    usa = r.entity('usa').field('economy.gdp')
    print(f'{path}: USA GDP = {usa:.3e}')
"
```

Expected: all three scenarios complete without exceptions. baseline.yaml USA GDP should be very close to Phase 2's $27.74T (cascade effects from baseline events should be minor). sanctions_cascade.yaml USA GDP is expected to be slightly different from Phase 2 because cascade effects now propagate to USA from sanctioned entities — document whatever the new value is.

- [ ] **Step 3: Verify AFFECTS edges populate Kuzu**

```bash
python -c "
from aisim.world import World
w = World.from_scenario('scenarios/sanctions_cascade.yaml')
w.quiet = True
w.run()
result = w.graph._conn.execute(
    'MATCH (e:Event)-[a:AFFECTS]->(x:Entity) '
    'RETURN a.hop_depth, COUNT(a)'
)
by_depth = {}
while result.has_next():
    row = result.get_next()
    by_depth[row[0]] = row[1]
print('AFFECTS edges by hop_depth:', by_depth)
w.cleanup()
"
```

Expected: output like `{1: N, 2: M, ...}` with N+M+... >= 1.

- [ ] **Step 4: Final commit closing the phase**

```bash
git commit --allow-empty -m "chore(phase3): integration validation complete — consequence engine live"
```

---

## Self-Review Checklist

- [x] **Spec coverage (Section 5 of spec):**
  - `ConsequenceEngine` class — Task 6
  - Cascade traversal (depth 0, 1, 2+) — Tasks 2, 6 (depth 0 handled by existing `handle_event`, not by the cascade engine; depths 1+ handled here)
  - Cascade controls (max_depth, min_weight, confidence_floor, cycle_detection) — Task 6
  - `DomainEffectResolver` interface — Task 5 (Protocol) + 5 (Economics impl)
  - `AttributeEffect` + `ConsequenceMap` data structures — Task 3
  - Magnitude classification (major/moderate/minor) — Task 3
  - Horizon classification (immediate/medium/long) — Task 3 + 6
  - AFFECTS edges written to Kuzu — Task 1 (schema) + 6 (writer)
  - MUTATES + TRIGGERS tables — Task 1 (schema only; MVP doesn't populate them — domains still emit StateChanges for direct mutations; Phase 6 populates TRIGGERS; MUTATES remains available for future instrumentation)
  - PathClassifier edge-type → domain mapping — Task 4
  - Cycle detection (same-attr collision: strongest wins) — Task 6
  - sanctions_cascade.yaml produces multi-hop consequences — Task 8 (test)
  - ConsequenceMap contains layered results — Task 6 + 8

- [x] **Phase 3 non-goals respected:**
  - No CONFIRMED_BY edges (Phase 6 adds the prediction matcher)
  - No bitemporal queries (Phase 4)
  - No branching (Phase 5)
  - All 12 domains don't need `compute_cascade_effect` — MVP ships with EconomicsDomain only; others return `[]` by default. Spec allows this staged rollout.

- [x] **Placeholder scan:** No TBDs. Every code block is concrete. The only TBD-adjacent language is in Task 2 Step 4 ("adapt by printing a sample relationship") which is intentional operational guidance, not a placeholder.

- [x] **Type consistency:**
  - `cascade_query(origin_eid, max_depth, min_weight) -> list[dict]` with keys `{affected_eid, rel_types, weights, node_chain, depth}` — consistent Tasks 2, 6.
  - `compute_cascade_effect(entity_eid, path, attenuation, event, world) -> list[AttributeEffect]` — consistent Tasks 5, 6.
  - `AttributeEffect(component, field, delta, horizon)` — consistent Tasks 3, 5.
  - `Consequence(entity_eid, entity_name, component, field, impact, direction, horizon, confidence, hop_depth, path, domains_involved)` — consistent Tasks 3, 6.
  - `ConsequenceMap.add_consequence / add_mutation / add_triggered / summary` — consistent Tasks 3, 6.
  - `bulk_create_affects(rows)` — consistent Tasks 1, 6.
  - `ConsequenceEngine(domains, entity_name_lookup, max_depth, min_weight, confidence_floor)` constructor — consistent Tasks 6, 7.

- [x] **Spec-required cascade controls (spec line 361-370):**
  - max_depth (5), min_weight (0.05), confidence_floor (0.01), cycle_detection — Task 6 implements all
  - max_chain_depth (10), per_tick_event_budget (200), min_trigger_delay (0.1), event_dedup_window (1.0) — Phase 3 MVP doesn't generate cascade-triggered events, so these controls don't apply yet. Phase 6 needs them once triggered events become real. Noting this as an intentional scope deferral.
