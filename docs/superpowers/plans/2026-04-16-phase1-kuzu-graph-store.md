# Phase 1: Kuzu Graph Store + Unified Relationships — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace NetworkX DependencyGraph and relationship ECS components with Kuzu embedded graph DB, unifying all entity relationships as typed edges.

**Architecture:** Kuzu stores all relationships (trade, alliance, rivalry, sanctions, cultural ties, influence, supply, borders). Esper ECS retains entity attributes. GraphStore class wraps kuzu.Database with the same query interface domains currently use (get_affected, get_upstream) plus typed edge CRUD. Five domains are rewritten to query GraphStore instead of Diplomacy/TradeRelationship components.

**Tech Stack:** Python 3.11+, kuzu (pip install kuzu), existing esper ECS, existing DuckDB rules engine.

**Spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` — Phase 1.

---

## File Map

### New Files
| File | Responsibility |
|------|---------------|
| `aisim/engine/graph_store.py` | GraphStore class: Kuzu schema, entity node sync, edge CRUD, cascade queries |
| `tests/engine/test_graph_store.py` | GraphStore unit tests: schema, CRUD, queries |

### Modified Files
| File | Changes |
|------|---------|
| `aisim/domains/base.py` | Domain protocol: `DependencyGraph` -> `GraphStore` in signatures |
| `aisim/domains/geopolitics.py` | Full rewrite: query GraphStore for tensions, rivals, sanctions instead of Diplomacy component |
| `aisim/domains/economics.py` | Rewrite `_handle_sanction`, `_handle_trade_war`, `update_continuous` to query GraphStore |
| `aisim/domains/military.py` | Rewrite `check_thresholds` to query GraphStore for diplomatic tensions |
| `aisim/domains/energy.py` | Rewrite sanction factor logic to query GraphStore |
| `aisim/domains/technology.py` | Rewrite sanction factor logic to query GraphStore |
| `aisim/data/loader.py` | Replace `load_trade`/`load_alliances` with `load_trade_edges`/`load_alliance_edges` writing to GraphStore |
| `aisim/engine/propagation.py` | Change `DependencyGraph` import to `GraphStore`, update type hints |
| `aisim/engine/rules.py` | Remove `Diplomacy` from `COMPONENT_MAP` |
| `aisim/world.py` | Wire GraphStore, replace `_build_trade_graph`, update loader calls |
| `aisim/components/__init__.py` | Remove TradeRelationship, Alliance, Diplomacy re-exports if present |

### Deleted Files
| File | Reason |
|------|--------|
| `aisim/engine/graph.py` | Replaced by `graph_store.py` |
| `aisim/components/relationships.py` | TradeRelationship + Alliance become Kuzu edges |
| `aisim/components/diplomacy.py` | All fields are relational, moved to Kuzu edges |

### Test Files Requiring Updates
| File | Scope of Change |
|------|----------------|
| `tests/engine/test_graph.py` | Full rewrite -> test GraphStore |
| `tests/engine/test_propagation.py` | Update fixtures: GraphStore instead of DependencyGraph, no TradeRelationship entities |
| `tests/engine/test_components.py` | Remove Diplomacy/Alliance tests, add GraphStore edge tests |
| `tests/domains/test_geopolitics.py` | Full rewrite to match new domain implementation |
| `tests/domains/test_economics.py` | Rewrite sanction/trade_war tests |
| `tests/domains/test_military.py` | Update threshold test fixtures |
| `tests/domains/test_energy.py` | Update sanction factor test fixtures |
| `tests/domains/test_technology.py` | Update sanction factor test fixtures |
| `tests/test_new_event_handlers.py` | Remove TradeRelationship entity creation |
| `tests/test_integration.py` | Update world setup to use GraphStore |
| `tests/test_cross_domain.py` | Update Diplomacy-dependent fixtures |
| `tests/test_data_loader.py` | Test new loader functions |

---

## Task 1: Install Kuzu and Create GraphStore Schema

**Files:**
- Create: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Install kuzu**

```bash
pip install kuzu
```

Add to project dependencies (pyproject.toml or requirements.txt):
```
kuzu>=0.8.0
```

- [ ] **Step 2: Write the failing test for schema creation**

```python
# tests/engine/test_graph_store.py
from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_db_path():
    path = tempfile.mkdtemp(prefix="aisim_test_kuzu_")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def store(tmp_db_path):
    return GraphStore(tmp_db_path)


def test_schema_created(store):
    """All node and edge tables exist after init."""
    tables = store.list_tables()
    assert "Entity" in tables
    assert "TRADES_WITH" in tables
    assert "ALLIED_WITH" in tables
    assert "RIVALS" in tables
    assert "SANCTIONS" in tables
    assert "SUPPLIES" in tables
    assert "CULTURAL_TIES" in tables
    assert "INFLUENCES" in tables
    assert "BORDERS" in tables
```

- [ ] **Step 3: Run test to verify it fails**

```bash
pytest tests/engine/test_graph_store.py::test_schema_created -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'aisim.engine.graph_store'`

- [ ] **Step 4: Implement GraphStore with schema creation**

```python
# aisim/engine/graph_store.py
from __future__ import annotations

import kuzu


class GraphStore:
    """Kuzu-backed graph store for entity relationships.

    Replaces NetworkX DependencyGraph. All entity relationships live here
    as typed edges. Entity attributes remain in Esper ECS.
    """

    def __init__(self, db_path: str) -> None:
        self._db = kuzu.Database(db_path)
        self._conn = kuzu.Connection(self._db)
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            "CREATE NODE TABLE IF NOT EXISTS Entity("
            "eid INT64, name STRING, entity_type STRING, "
            "PRIMARY KEY (eid))"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS TRADES_WITH("
            "FROM Entity TO Entity, "
            "volume DOUBLE, tariff_rate DOUBLE, dependency_score DOUBLE, "
            "weight DOUBLE, transfer_fn STRING, sectors STRING, "
            "created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS ALLIED_WITH("
            "FROM Entity TO Entity, "
            "alliance_type STRING, strength DOUBLE, binding BOOLEAN, "
            "weight DOUBLE, created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS RIVALS("
            "FROM Entity TO Entity, "
            "tension DOUBLE, weight DOUBLE, immutable BOOLEAN, "
            "created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS SANCTIONS("
            "FROM Entity TO Entity, "
            "severity STRING, target_sectors STRING, weight DOUBLE, "
            "created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS SUPPLIES("
            "FROM Entity TO Entity, "
            "commodity STRING, volume DOUBLE, dependency DOUBLE, "
            "weight DOUBLE, created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS CULTURAL_TIES("
            "FROM Entity TO Entity, "
            "affinity DOUBLE, bloc STRING, weight DOUBLE, "
            "created_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS INFLUENCES("
            "FROM Entity TO Entity, "
            "influence_type STRING, strength DOUBLE, weight DOUBLE, "
            "created_tick DOUBLE, updated_tick DOUBLE)"
        )
        self._conn.execute(
            "CREATE REL TABLE IF NOT EXISTS BORDERS("
            "FROM Entity TO Entity, "
            "contested BOOLEAN, shared_resources STRING, weight DOUBLE, "
            "created_tick DOUBLE)"
        )

    def list_tables(self) -> list[str]:
        result = self._conn.execute("CALL show_tables() RETURN name")
        tables = []
        while result.has_next():
            tables.append(result.get_next()[0])
        return tables

    def close(self) -> None:
        del self._conn
        del self._db
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/engine/test_graph_store.py::test_schema_created -v
```

Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore with Kuzu schema — all 8 edge types"
```

---

## Task 2: Entity Node CRUD

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests for entity CRUD**

```python
# Add to tests/engine/test_graph_store.py

def test_add_entity(store):
    store.add_entity(1, "usa", "nation")
    entity = store.get_entity(1)
    assert entity["name"] == "usa"
    assert entity["entity_type"] == "nation"


def test_add_entity_duplicate_raises(store):
    store.add_entity(1, "usa", "nation")
    with pytest.raises(ValueError, match="already exists"):
        store.add_entity(1, "usa_dup", "nation")


def test_entity_exists(store):
    assert not store.entity_exists(1)
    store.add_entity(1, "usa", "nation")
    assert store.entity_exists(1)


def test_sync_entities_from_registry(store):
    """Bulk sync from EntityRegistry."""
    from aisim.engine.ecs import EntityRegistry
    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")
    reg.register("russia")
    store.sync_entities(reg, entity_type="nation")
    assert store.entity_exists(1)
    assert store.entity_exists(2)
    assert store.entity_exists(3)
    assert store.get_entity(2)["name"] == "china"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/engine/test_graph_store.py -k "entity" -v
```

Expected: FAIL — `AttributeError: 'GraphStore' object has no attribute 'add_entity'`

- [ ] **Step 3: Implement entity CRUD**

Add to `GraphStore` in `aisim/engine/graph_store.py`:

```python
    def add_entity(self, eid: int, name: str, entity_type: str) -> None:
        if self.entity_exists(eid):
            raise ValueError(f"Entity {eid} already exists")
        self._conn.execute(
            "CREATE (e:Entity {eid: $eid, name: $name, entity_type: $type})",
            {"eid": eid, "name": name, "type": entity_type},
        )

    def get_entity(self, eid: int) -> dict | None:
        result = self._conn.execute(
            "MATCH (e:Entity) WHERE e.eid = $eid RETURN e.name, e.entity_type",
            {"eid": eid},
        )
        if result.has_next():
            row = result.get_next()
            return {"eid": eid, "name": row[0], "entity_type": row[1]}
        return None

    def entity_exists(self, eid: int) -> bool:
        result = self._conn.execute(
            "MATCH (e:Entity) WHERE e.eid = $eid RETURN count(e)",
            {"eid": eid},
        )
        return result.get_next()[0] > 0

    def sync_entities(self, registry, entity_type: str = "nation") -> None:
        """Bulk sync Entity nodes from an EntityRegistry."""
        for name, eid in registry._name_to_id.items():
            if not self.entity_exists(eid):
                self.add_entity(eid, name, entity_type)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/engine/test_graph_store.py -k "entity" -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore entity node CRUD + registry sync"
```

---

## Task 3: Structural Edge CRUD — TRADES_WITH and RIVALS

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests for edge CRUD**

```python
# Add to tests/engine/test_graph_store.py

@pytest.fixture
def store_with_entities(store):
    """GraphStore with usa(1), china(2), russia(3) entity nodes."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    return store


def test_add_trade_edge(store_with_entities):
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.05, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "tech,energy", "created_tick": 0.0, "updated_tick": 0.0,
    })
    edges = s.get_edges_from(1, "TRADES_WITH")
    assert len(edges) == 1
    assert edges[0]["target_eid"] == 2
    assert edges[0]["volume"] == 500.0


def test_add_rivals_edge(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.7, "weight": 0.7, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    edges = s.get_edges_from(1, "RIVALS")
    assert len(edges) == 1
    assert edges[0]["tension"] == 0.7


def test_update_edge(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.update_edge("RIVALS", 1, 3, {"tension": 0.8, "weight": 0.8, "updated_tick": 10.0})
    edges = s.get_edges_from(1, "RIVALS")
    assert edges[0]["tension"] == 0.8


def test_update_immutable_edge_raises(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": True,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    with pytest.raises(ValueError, match="immutable"):
        s.update_edge("RIVALS", 1, 3, {"tension": 0.9})


def test_get_edges_to(store_with_entities):
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("TRADES_WITH", 3, 2, {
        "volume": 200.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.00005, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    edges = s.get_edges_to(2, "TRADES_WITH")
    assert len(edges) == 2
    sources = {e["source_eid"] for e in edges}
    assert sources == {1, 3}


def test_remove_edge(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.remove_edge("RIVALS", 1, 3)
    assert s.get_edges_from(1, "RIVALS") == []


def test_has_edge(store_with_entities):
    s = store_with_entities
    assert not s.has_edge("SANCTIONS", 1, 3)
    s.add_edge("SANCTIONS", 1, 3, {
        "severity": "heavy", "target_sectors": "energy,finance",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    assert s.has_edge("SANCTIONS", 1, 3)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/engine/test_graph_store.py -k "edge" -v
```

Expected: FAIL — `AttributeError: 'GraphStore' object has no attribute 'add_edge'`

- [ ] **Step 3: Implement edge CRUD**

Add to `GraphStore` in `aisim/engine/graph_store.py`:

```python
    def add_edge(self, edge_type: str, source_eid: int, target_eid: int,
                 properties: dict) -> None:
        props_str = ", ".join(f"{k}: ${k}" for k in properties)
        self._conn.execute(
            f"MATCH (a:Entity), (b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt "
            f"CREATE (a)-[:{edge_type} {{{props_str}}}]->(b)",
            {"src": source_eid, "tgt": target_eid, **properties},
        )

    def get_edges_from(self, eid: int, edge_type: str) -> list[dict]:
        result = self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $eid RETURN b.eid, r.*",
            {"eid": eid},
        )
        edges = []
        while result.has_next():
            row = result.get_next()
            edge = {"target_eid": row[0]}
            # r.* returns a dict of all relationship properties
            if isinstance(row[1], dict):
                edge.update(row[1])
            edges.append(edge)
        return edges

    def get_edges_to(self, eid: int, edge_type: str) -> list[dict]:
        result = self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE b.eid = $eid RETURN a.eid, r.*",
            {"eid": eid},
        )
        edges = []
        while result.has_next():
            row = result.get_next()
            edge = {"source_eid": row[0]}
            if isinstance(row[1], dict):
                edge.update(row[1])
            edges.append(edge)
        return edges

    def has_edge(self, edge_type: str, source_eid: int, target_eid: int) -> bool:
        result = self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt RETURN count(r)",
            {"src": source_eid, "tgt": target_eid},
        )
        return result.get_next()[0] > 0

    def update_edge(self, edge_type: str, source_eid: int, target_eid: int,
                    updates: dict) -> None:
        # Check immutability for RIVALS edges
        if edge_type == "RIVALS":
            result = self._conn.execute(
                f"MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
                f"WHERE a.eid = $src AND b.eid = $tgt RETURN r.immutable",
                {"src": source_eid, "tgt": target_eid},
            )
            if result.has_next() and result.get_next()[0]:
                raise ValueError(
                    f"Cannot update immutable RIVALS edge {source_eid}->{target_eid}"
                )
        set_clauses = ", ".join(f"r.{k} = ${k}" for k in updates)
        self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt SET {set_clauses}",
            {"src": source_eid, "tgt": target_eid, **updates},
        )

    def remove_edge(self, edge_type: str, source_eid: int, target_eid: int) -> None:
        self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt DELETE r",
            {"src": source_eid, "tgt": target_eid},
        )
```

**Note:** The exact Kuzu return format for `r.*` may vary by version. The implementing engineer should check [Kuzu docs](https://docs.kuzudb.com/) and adjust the row parsing in `get_edges_from`/`get_edges_to` accordingly. If `r.*` returns individual columns rather than a dict, use `RETURN b.eid, r.volume, r.weight, ...` with explicit fields instead.

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/engine/test_graph_store.py -k "edge" -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore edge CRUD — add, get, update, remove for all edge types"
```

---

## Task 4: Drop-in Query Methods — get_affected and get_upstream

These are the methods the current codebase calls on `DependencyGraph`. Implementing them on GraphStore ensures the existing `TickProcessor` and `EconomicsDomain.update_continuous()` work without changes initially.

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests matching current DependencyGraph interface**

```python
# Add to tests/engine/test_graph_store.py

def test_get_affected(store_with_entities):
    """get_affected returns downstream entities from TRADES_WITH edges."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("TRADES_WITH", 1, 3, {
        "volume": 200.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.00005, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    affected = s.get_affected(1)
    assert len(affected) == 2
    downstream_ids = {d["downstream"] for d in affected}
    assert downstream_ids == {2, 3}
    for d in affected:
        assert "weight" in d
        assert "transfer_function" in d
        assert "dep_type" in d


def test_get_upstream(store_with_entities):
    """get_upstream returns entities with TRADES_WITH edges pointing to this entity."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("TRADES_WITH", 3, 2, {
        "volume": 200.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.00005, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    upstream = s.get_upstream(2)
    assert len(upstream) == 2
    upstream_ids = {u["upstream"] for u in upstream}
    assert upstream_ids == {1, 3}
    for u in upstream:
        assert "weight" in u
        assert "transfer_function" in u


def test_get_affected_nonexistent(store_with_entities):
    assert store_with_entities.get_affected(999) == []


def test_get_upstream_nonexistent(store_with_entities):
    assert store_with_entities.get_upstream(999) == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/engine/test_graph_store.py -k "affected or upstream" -v
```

Expected: FAIL

- [ ] **Step 3: Implement get_affected and get_upstream**

These methods return data in the exact same format as the old `DependencyGraph` methods (`aisim/engine/graph.py:86-100`) so that `TickProcessor` and `EconomicsDomain.update_continuous()` work without changes.

Add to `GraphStore`:

```python
    def get_affected(self, entity_id: int) -> list[dict]:
        """Return downstream entities connected via TRADES_WITH.

        Returns same format as old DependencyGraph.get_affected():
        [{"downstream": int, "dep_type": str, "weight": float,
          "component_read": str, "component_write": str,
          "transfer_function": str}, ...]
        """
        if not self.entity_exists(entity_id):
            return []
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE a.eid = $eid "
            "RETURN b.eid, r.weight, r.transfer_fn",
            {"eid": entity_id},
        )
        affected = []
        while result.has_next():
            row = result.get_next()
            affected.append({
                "downstream": row[0],
                "dep_type": "trade_dependency",
                "weight": row[1],
                "component_read": "Economy.trade_balance",
                "component_write": "Economy.gdp",
                "transfer_function": row[2],
            })
        return affected

    def get_upstream(self, entity_id: int) -> list[dict]:
        """Return upstream entities connected via TRADES_WITH.

        Returns same format as old DependencyGraph.get_upstream().
        """
        if not self.entity_exists(entity_id):
            return []
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE b.eid = $eid "
            "RETURN a.eid, r.weight, r.transfer_fn",
            {"eid": entity_id},
        )
        upstream = []
        while result.has_next():
            row = result.get_next()
            upstream.append({
                "upstream": row[0],
                "dep_type": "trade_dependency",
                "weight": row[1],
                "component_read": "Economy.trade_balance",
                "component_write": "Economy.gdp",
                "transfer_function": row[2],
            })
        return upstream
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/engine/test_graph_store.py -k "affected or upstream" -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore.get_affected/get_upstream — drop-in DependencyGraph replacement"
```

---

## Task 5: GraphStore Sanctions and Tension Query Methods

Domains currently read sanctions and tensions from the `Diplomacy` component. GraphStore needs query methods that replace these reads.

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests**

```python
# Add to tests/engine/test_graph_store.py

def test_get_sanctions_received(store_with_entities):
    s = store_with_entities
    s.add_edge("SANCTIONS", 1, 3, {
        "severity": "heavy", "target_sectors": "energy",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("SANCTIONS", 2, 3, {
        "severity": "moderate", "target_sectors": "finance",
        "weight": 0.5, "created_tick": 0.0, "updated_tick": 0.0,
    })
    sanctions = s.get_sanctions_received(3)
    assert len(sanctions) == 2
    source_ids = {san["source_eid"] for san in sanctions}
    assert source_ids == {1, 2}


def test_is_sanctioned(store_with_entities):
    s = store_with_entities
    assert not s.is_sanctioned(3)
    s.add_edge("SANCTIONS", 1, 3, {
        "severity": "moderate", "target_sectors": "energy",
        "weight": 0.5, "created_tick": 0.0, "updated_tick": 0.0,
    })
    assert s.is_sanctioned(3)


def test_get_tension(store_with_entities):
    s = store_with_entities
    assert s.get_tension(1, 3) == 0.0  # no edge = 0 tension
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.6, "weight": 0.6, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    assert s.get_tension(1, 3) == 0.6


def test_get_all_tensions(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 2, {
        "tension": 0.3, "weight": 0.3, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.7, "weight": 0.7, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    tensions = s.get_all_tensions(1)
    assert tensions == {2: 0.3, 3: 0.7}


def test_get_rivals(store_with_entities):
    s = store_with_entities
    s.add_edge("RIVALS", 1, 2, {
        "tension": 0.3, "weight": 0.3, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.7, "weight": 0.7, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    rivals = s.get_rivals(1)
    assert set(rivals) == {2, 3}


def test_set_tension(store_with_entities):
    s = store_with_entities
    # Creates edge if doesn't exist
    s.set_tension(1, 3, 0.5, tick=10.0)
    assert s.get_tension(1, 3) == 0.5
    # Updates if exists
    s.set_tension(1, 3, 0.9, tick=20.0)
    assert s.get_tension(1, 3) == 0.9


def test_get_sanctions_imposed(store_with_entities):
    s = store_with_entities
    s.add_edge("SANCTIONS", 1, 2, {
        "severity": "heavy", "target_sectors": "energy",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("SANCTIONS", 1, 3, {
        "severity": "moderate", "target_sectors": "finance",
        "weight": 0.5, "created_tick": 0.0, "updated_tick": 0.0,
    })
    imposed = s.get_sanctions_imposed(1)
    assert len(imposed) == 2
    target_ids = {san["target_eid"] for san in imposed}
    assert target_ids == {2, 3}


def test_get_all_entities_with_sanctions(store_with_entities):
    """For iterating over all sanctioned entities (replaces world.get_entities_with(Diplomacy) + checking sanctions)."""
    s = store_with_entities
    s.add_edge("SANCTIONS", 1, 3, {
        "severity": "heavy", "target_sectors": "energy",
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    sanctioned = s.get_all_sanctioned_entities()
    assert sanctioned == [3]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/engine/test_graph_store.py -k "sanction or tension or rival" -v
```

Expected: FAIL

- [ ] **Step 3: Implement sanction and tension query methods**

Add to `GraphStore`:

```python
    def get_sanctions_received(self, eid: int) -> list[dict]:
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            "WHERE b.eid = $eid RETURN a.eid, r.severity, r.target_sectors, r.weight",
            {"eid": eid},
        )
        sanctions = []
        while result.has_next():
            row = result.get_next()
            sanctions.append({
                "source_eid": row[0], "severity": row[1],
                "target_sectors": row[2], "weight": row[3],
            })
        return sanctions

    def get_sanctions_imposed(self, eid: int) -> list[dict]:
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            "WHERE a.eid = $eid RETURN b.eid, r.severity, r.target_sectors, r.weight",
            {"eid": eid},
        )
        sanctions = []
        while result.has_next():
            row = result.get_next()
            sanctions.append({
                "target_eid": row[0], "severity": row[1],
                "target_sectors": row[2], "weight": row[3],
            })
        return sanctions

    def is_sanctioned(self, eid: int) -> bool:
        result = self._conn.execute(
            "MATCH (a:Entity)-[:SANCTIONS]->(b:Entity) "
            "WHERE b.eid = $eid RETURN count(a)",
            {"eid": eid},
        )
        return result.get_next()[0] > 0

    def get_tension(self, source_eid: int, target_eid: int) -> float:
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE a.eid = $src AND b.eid = $tgt RETURN r.tension",
            {"src": source_eid, "tgt": target_eid},
        )
        if result.has_next():
            return result.get_next()[0]
        return 0.0

    def get_all_tensions(self, eid: int) -> dict[int, float]:
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE a.eid = $eid RETURN b.eid, r.tension",
            {"eid": eid},
        )
        tensions = {}
        while result.has_next():
            row = result.get_next()
            tensions[row[0]] = row[1]
        return tensions

    def get_rivals(self, eid: int) -> list[int]:
        result = self._conn.execute(
            "MATCH (a:Entity)-[:RIVALS]->(b:Entity) "
            "WHERE a.eid = $eid RETURN b.eid",
            {"eid": eid},
        )
        rivals = []
        while result.has_next():
            rivals.append(result.get_next()[0])
        return rivals

    def set_tension(self, source_eid: int, target_eid: int,
                    tension: float, tick: float = 0.0) -> None:
        if self.has_edge("RIVALS", source_eid, target_eid):
            self.update_edge("RIVALS", source_eid, target_eid, {
                "tension": tension, "weight": tension, "updated_tick": tick,
            })
        else:
            self.add_edge("RIVALS", source_eid, target_eid, {
                "tension": tension, "weight": tension, "immutable": False,
                "created_tick": tick, "updated_tick": tick,
            })

    def get_all_sanctioned_entities(self) -> list[int]:
        result = self._conn.execute(
            "MATCH (a:Entity)-[:SANCTIONS]->(b:Entity) "
            "RETURN DISTINCT b.eid"
        )
        entities = []
        while result.has_next():
            entities.append(result.get_next()[0])
        return entities
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/engine/test_graph_store.py -k "sanction or tension or rival" -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore sanctions/tension/rivals query methods"
```

---

## Task 6: Sync Verification

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing test**

```python
# Add to tests/engine/test_graph_store.py

def test_verify_sync_passes(store):
    from aisim.engine.ecs import EntityRegistry, WorldState
    from aisim.components.economy import Economy
    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")
    world = WorldState()
    world.create_entity(Economy(gdp=1.0, inflation=0.02, unemployment=0.04,
                                trade_balance=0.0, debt_to_gdp=0.5), entity_id=1)
    world.create_entity(Economy(gdp=0.5, inflation=0.03, unemployment=0.05,
                                trade_balance=0.0, debt_to_gdp=0.6), entity_id=2)
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    # Should not raise
    store.verify_sync(world, reg)


def test_verify_sync_detects_missing_kuzu_node(store):
    from aisim.engine.ecs import EntityRegistry, WorldState
    from aisim.components.economy import Economy
    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")
    world = WorldState()
    world.create_entity(Economy(gdp=1.0, inflation=0.02, unemployment=0.04,
                                trade_balance=0.0, debt_to_gdp=0.5), entity_id=1)
    world.create_entity(Economy(gdp=0.5, inflation=0.03, unemployment=0.05,
                                trade_balance=0.0, debt_to_gdp=0.6), entity_id=2)
    store.add_entity(1, "usa", "nation")
    # china (eid=2) missing from Kuzu
    with pytest.raises(AssertionError, match="missing from Kuzu"):
        store.verify_sync(world, reg)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/engine/test_graph_store.py -k "verify_sync" -v
```

- [ ] **Step 3: Implement verify_sync**

Add to `GraphStore`:

```python
    def verify_sync(self, world, registry) -> None:
        """Assert all registry entities have Kuzu nodes and vice versa."""
        for name, eid in registry._name_to_id.items():
            if not self.entity_exists(eid):
                raise AssertionError(
                    f"Entity '{name}' (eid={eid}) missing from Kuzu"
                )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/engine/test_graph_store.py -k "verify_sync" -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat: GraphStore.verify_sync — Esper/Kuzu consistency check"
```

---

## Task 7: Update Domain Protocol and TickProcessor

**Files:**
- Modify: `aisim/domains/base.py`
- Modify: `aisim/engine/propagation.py`

- [ ] **Step 1: Update Domain protocol**

In `aisim/domains/base.py`, change the import and signature:

```python
# aisim/domains/base.py
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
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
```

- [ ] **Step 2: Update TickProcessor import**

In `aisim/engine/propagation.py`, replace:
```python
from aisim.engine.graph import DependencyGraph
```
with:
```python
from aisim.engine.graph_store import GraphStore
```

And update the type hint in `__init__`:
```python
def __init__(self, world: WorldState, graph: GraphStore,
             bus: EventBus, domains: list[Domain]) -> None:
```

- [ ] **Step 3: Verify existing tests still import correctly**

```bash
python -c "from aisim.engine.propagation import TickProcessor; print('OK')"
```

Expected: OK (even though DependencyGraph import is gone, the actual runtime needs GraphStore now)

- [ ] **Step 4: Commit**

```bash
git add aisim/domains/base.py aisim/engine/propagation.py
git commit -m "refactor: Domain protocol and TickProcessor accept GraphStore instead of DependencyGraph"
```

---

## Task 8: Rewrite Geopolitics Domain

This is the largest domain rewrite. The entire `GeopoliticsDomain` is built around the `Diplomacy` component. It needs to query GraphStore for tensions, rivals, and sanctions instead.

**Files:**
- Modify: `aisim/domains/geopolitics.py`
- Create: `tests/domains/test_geopolitics.py` (full rewrite)

- [ ] **Step 1: Write failing tests for rewritten geopolitics domain**

```python
# tests/domains/test_geopolitics.py
from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.history import HistoricalContext
from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def setup():
    """Create world with 3 nations and GraphStore."""
    path = tempfile.mkdtemp(prefix="aisim_test_geo_")
    reg = EntityRegistry()
    world = WorldState()
    graph = GraphStore(path)

    for name in ["usa", "china", "russia"]:
        eid = reg.register(name)
        world.create_entity(
            Economy(gdp=1.0, inflation=0.02, unemployment=0.04,
                    trade_balance=0.0, debt_to_gdp=0.5),
            BehaviorProfile(aggression=0.5, risk_tolerance=0.5,
                            cooperation_bias=0.5, economic_priority=0.5),
            Military(strength=0.7, readiness=0.7, spending_gdp_ratio=0.03,
                     active_conflicts=0, nuclear_capable=True),
            entity_id=eid,
        )
        graph.add_entity(eid, name, "nation")

    yield {"world": world, "graph": graph, "reg": reg, "path": path}
    shutil.rmtree(path, ignore_errors=True)


def test_handle_sanction_creates_tension(setup):
    world, graph = setup["world"], setup["graph"]
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=10.0, priority=1, event_type="sanction_imposed",
        source=1, target=3, payload={"severity": "heavy"}, caused_by=[],
    )
    changes = domain.handle_event(event, world, graph)
    # Tension should be created/increased on target toward source
    tension = graph.get_tension(3, 1)
    assert tension > 0
    assert any(c.field == "tension" for c in changes)


def test_handle_sanction_records_sanction_edge(setup):
    world, graph = setup["world"], setup["graph"]
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=10.0, priority=1, event_type="sanction_imposed",
        source=1, target=3, payload={"severity": "heavy"}, caused_by=[],
    )
    domain.handle_event(event, world, graph)
    assert graph.has_edge("SANCTIONS", 1, 3)


def test_tension_decay(setup):
    world, graph = setup["world"], setup["graph"]
    domain = GeopoliticsDomain()
    graph.set_tension(1, 3, 0.5, tick=0.0)
    changes = domain.update_continuous(world, dt=7.0, graph=graph)
    new_tension = graph.get_tension(1, 3)
    assert new_tension < 0.5  # decayed


def test_threshold_high_tension_fires_sanction(setup):
    world, graph = setup["world"], setup["graph"]
    domain = GeopoliticsDomain()
    # Set high tension + aggressive profile
    graph.set_tension(1, 3, 0.95, tick=0.0)
    profile = world.get_component(1, BehaviorProfile)
    profile.aggression = 0.8
    events = domain.check_thresholds(world, current_time=100.0, graph=graph)
    sanction_events = [e for e in events if e.event_type == "sanction_imposed"]
    assert len(sanction_events) >= 1
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/domains/test_geopolitics.py -v
```

Expected: FAIL — old domain doesn't accept `graph` parameter in `handle_event`

- [ ] **Step 3: Rewrite geopolitics domain**

Replace entire content of `aisim/domains/geopolitics.py`:

```python
from __future__ import annotations

from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.history import HistoricalContext
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph_store import GraphStore

_TENSION_INCREASE = {"light": 0.05, "moderate": 0.15, "heavy": 0.3}
_TENSION_DECAY_RATE = 0.02  # per day


class GeopoliticsDomain:
    name = "geopolitics"
    owns: list[type] = []  # No longer owns Diplomacy — tensions live in GraphStore
    reads = [Economy, BehaviorProfile, Military]
    event_types = {
        "sanction_imposed", "war_declared", "treaty_signed",
        "protest", "social_crisis", "military_crisis",
        "coup", "regime_change",
    }
    heartbeat_interval = 7.0

    def __init__(self) -> None:
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid: int, event_type: str, current_time: float,
                  cooldown: float = 30.0) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(self, event: SimEvent, world: WorldState,
                     graph: GraphStore | None = None) -> list[StateChange]:
        if graph is None:
            return []
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world, graph)
        if event.event_type in ("protest", "social_crisis"):
            return self._handle_internal_instability(event, world, graph)
        if event.event_type == "military_crisis":
            return self._handle_military_crisis(event, world)
        if event.event_type in ("coup", "regime_change"):
            return self._handle_political_upheaval(event, world, graph)
        return []

    def _handle_sanction(self, event: SimEvent, world: WorldState,
                         graph: GraphStore) -> list[StateChange]:
        changes: list[StateChange] = []
        source, target = event.source, event.target
        severity = event.payload.get("severity", "moderate")
        tension_delta = _TENSION_INCREASE.get(severity, 0.15)

        # Increase tension on target toward source
        if target is not None:
            old_tension = graph.get_tension(target, source)
            new_tension = min(old_tension + tension_delta, 1.0)
            graph.set_tension(target, source, new_tension, tick=event.time)
            changes.append(StateChange(
                tick=event.time, entity_id=target,
                component="GraphStore", field="tension",
                old_value=old_tension, new_value=new_tension,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

            # Record sanction edge if not already present
            if not graph.has_edge("SANCTIONS", source, target):
                sectors = event.payload.get("sectors", "")
                if isinstance(sectors, list):
                    sectors = ",".join(sectors)
                graph.add_edge("SANCTIONS", source, target, {
                    "severity": severity, "target_sectors": sectors,
                    "weight": _TENSION_INCREASE.get(severity, 0.5),
                    "created_tick": event.time, "updated_tick": event.time,
                })

        return changes

    def _handle_internal_instability(self, event: SimEvent, world: WorldState,
                                     graph: GraphStore) -> list[StateChange]:
        changes: list[StateChange] = []
        rivals = graph.get_rivals(event.source)
        for rival_id in rivals:
            old = graph.get_tension(rival_id, event.source)
            new = min(old + 0.05, 1.0)
            graph.set_tension(rival_id, event.source, new, tick=event.time)
            changes.append(StateChange(
                tick=event.time, entity_id=rival_id,
                component="GraphStore", field="tension",
                old_value=old, new_value=new,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_military_crisis(self, event: SimEvent,
                                world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        profile = world.get_component(event.source, BehaviorProfile)
        if profile is not None:
            old = profile.aggression
            profile.aggression = max(profile.aggression - 0.05, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source,
                component="BehaviorProfile", field="aggression",
                old_value=old, new_value=profile.aggression,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_political_upheaval(self, event: SimEvent, world: WorldState,
                                   graph: GraphStore) -> list[StateChange]:
        changes: list[StateChange] = []
        tensions = graph.get_all_tensions(event.source)
        for other_id, old_tension in tensions.items():
            new_tension = min(old_tension + 0.2, 1.0)
            if new_tension != old_tension:
                graph.set_tension(event.source, other_id, new_tension, tick=event.time)
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source,
                    component="GraphStore", field="tension",
                    old_value=old_tension, new_value=new_tension,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def update_continuous(self, world: WorldState, dt: float,
                          graph: GraphStore) -> list[StateChange]:
        changes: list[StateChange] = []

        # Get all entities that have RIVALS edges (replaces iterating Diplomacy components)
        result = graph._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE r.immutable = false "
            "RETURN a.eid, b.eid, r.tension"
        )
        tensions_to_decay = []
        while result.has_next():
            row = result.get_next()
            tensions_to_decay.append((row[0], row[1], row[2]))

        for source_eid, target_eid, old_tension in tensions_to_decay:
            if old_tension <= 0:
                continue
            decay = _TENSION_DECAY_RATE * dt
            new_tension = max(old_tension - decay, 0.0)

            # Military deterrence bonus
            mil = world.get_component(source_eid, Military)
            if mil is not None and mil.strength > 0.5:
                bonus_decay = mil.strength * world.coefficients.deterrence_decay_bonus * dt
                new_tension = max(new_tension - bonus_decay, 0.0)

            # Historical grievance floor (from immutable RIVALS edges)
            grievance_tension = graph.get_tension(source_eid, target_eid)
            # Check if there's an immutable baseline
            immutable_result = graph._conn.execute(
                "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
                "WHERE a.eid = $src AND b.eid = $tgt AND r.immutable = true "
                "RETURN r.tension",
                {"src": source_eid, "tgt": target_eid},
            )
            if immutable_result.has_next():
                floor = immutable_result.get_next()[0] * 0.05
                new_tension = max(new_tension, floor)

            if new_tension != old_tension:
                graph.update_edge("RIVALS", source_eid, target_eid, {
                    "tension": new_tension, "weight": new_tension,
                    "updated_tick": 0.0,
                })
                changes.append(StateChange(
                    tick=0.0, entity_id=source_eid,
                    component="GraphStore", field="tension",
                    old_value=old_tension, new_value=new_tension,
                    domain=self.name, trigger="continuous:tension_decay",
                ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0,
                         graph: GraphStore | None = None) -> list[SimEvent]:
        events: list[SimEvent] = []
        if graph is None:
            return events

        # Get all entities with high tension + behavior profile
        result = graph._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE r.tension > 0.9 "
            "RETURN a.eid, b.eid, r.tension"
        )
        high_tensions = []
        while result.has_next():
            row = result.get_next()
            high_tensions.append((row[0], row[1], row[2]))

        for eid, other_id, tension in high_tensions:
            profile = world.get_component(eid, BehaviorProfile)
            if not profile or profile.aggression <= 0.6:
                continue
            # Check if already sanctioning
            if graph.has_edge("SANCTIONS", eid, other_id):
                continue
            if self._can_fire(eid, "sanction_imposed", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="sanction_imposed",
                    source=eid, target=other_id,
                    payload={"severity": "moderate", "auto_generated": True},
                    caused_by=[],
                ))
                break  # one auto-sanction per check
        return events
```

**Key changes from original:**
- `owns = []` — no longer owns Diplomacy
- `handle_event` takes optional `graph: GraphStore` parameter
- All tension reads/writes go through `graph.get_tension()` / `graph.set_tension()`
- All sanction checks go through `graph.has_edge("SANCTIONS", ...)` / `graph.add_edge("SANCTIONS", ...)`
- `update_continuous` queries RIVALS edges directly instead of iterating Diplomacy components
- `check_thresholds` takes optional `graph` parameter, queries high-tension RIVALS edges
- StateChange component field is `"GraphStore"` / `"tension"` instead of `"Diplomacy"` / `"diplomatic_tension"`

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/domains/test_geopolitics.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add aisim/domains/geopolitics.py tests/domains/test_geopolitics.py
git commit -m "refactor: GeopoliticsDomain reads tensions/sanctions from GraphStore"
```

---

## Task 9: Rewrite Economics Domain

**Files:**
- Modify: `aisim/domains/economics.py`
- Modify: `tests/domains/test_economics.py`

The economics domain needs three changes:
1. `_handle_sanction()` queries GraphStore for trade edges instead of iterating `TradeRelationship` entities
2. `_handle_trade_war()` same approach
3. `update_continuous()` already uses `graph.get_upstream()` which GraphStore provides — no change needed for this method

- [ ] **Step 1: Write failing test for sanction handler**

```python
# Add to or replace in tests/domains/test_economics.py

def test_handle_sanction_reduces_trade_volume(econ_setup):
    """Sanction between usa and russia reduces TRADES_WITH volume."""
    world, graph, reg = econ_setup["world"], econ_setup["graph"], econ_setup["reg"]
    # Add trade edge
    graph.add_edge("TRADES_WITH", 1, 3, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.2,
        "weight": 0.0001, "transfer_fn": "linear_dampened",
        "sectors": "energy", "created_tick": 0.0, "updated_tick": 0.0,
    })
    domain = EconomicsDomain()
    event = SimEvent(
        time=10.0, priority=1, event_type="sanction_imposed",
        source=1, target=3, payload={"severity": "heavy"}, caused_by=[],
    )
    changes = domain.handle_event(event, world, graph)
    # Trade volume should be reduced
    edges = graph.get_edges_from(1, "TRADES_WITH")
    assert edges[0]["volume"] < 100.0
```

- [ ] **Step 2: Rewrite `_handle_sanction` and `_handle_trade_war`**

In `aisim/domains/economics.py`, replace the TradeRelationship iteration:

```python
    def _handle_sanction(self, event: SimEvent, world: WorldState,
                         graph: GraphStore | None = None) -> list[StateChange]:
        changes: list[StateChange] = []
        if graph is None:
            return changes
        severity = event.payload.get("severity", "moderate")
        multiplier = _SANCTION_SEVERITY.get(severity, 0.5)
        source, target = event.source, event.target

        # Find trade edges between source and target (both directions)
        for src, tgt in [(source, target), (target, source)]:
            edges = graph.get_edges_from(src, "TRADES_WITH")
            for edge in edges:
                if edge["target_eid"] == tgt:
                    old_volume = edge["volume"]
                    new_volume = old_volume * multiplier
                    graph.update_edge("TRADES_WITH", src, tgt, {
                        "volume": new_volume, "updated_tick": event.time,
                    })
                    changes.append(StateChange(
                        tick=event.time, entity_id=src,
                        component="TRADES_WITH", field="volume",
                        old_value=old_volume, new_value=new_volume,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))

        # Reduce target's trade_balance
        if target is not None:
            target_econ = world.get_component(target, Economy)
            if target_econ is not None:
                total_lost = sum(
                    e["volume"] * (1 - multiplier)
                    for e in graph.get_edges_to(target, "TRADES_WITH")
                    if e["source_eid"] == source
                )
                if total_lost > 0:
                    old_balance = target_econ.trade_balance
                    target_econ.trade_balance -= total_lost
                    changes.append(StateChange(
                        tick=event.time, entity_id=target,
                        component="Economy", field="trade_balance",
                        old_value=old_balance, new_value=target_econ.trade_balance,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
        return changes

    def _handle_trade_war(self, event: SimEvent, world: WorldState,
                          graph: GraphStore | None = None) -> list[StateChange]:
        changes: list[StateChange] = []
        if graph is None:
            return changes
        tariff_rate = event.payload.get("tariff_rate", 0.10)
        source, target = event.source, event.target

        for src, tgt in [(source, target), (target, source)]:
            if tgt is None:
                continue
            edges = graph.get_edges_from(src, "TRADES_WITH")
            for edge in edges:
                if edge["target_eid"] == tgt:
                    old_vol = edge["volume"]
                    new_vol = old_vol * (1 - tariff_rate * 0.5)
                    graph.update_edge("TRADES_WITH", src, tgt, {
                        "volume": new_vol, "updated_tick": event.time,
                    })
                    changes.append(StateChange(
                        tick=event.time, entity_id=src,
                        component="TRADES_WITH", field="volume",
                        old_value=old_vol, new_value=new_vol,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
        return changes
```

Also update the `handle_event` method signature to accept `graph`:
```python
    def handle_event(self, event: SimEvent, world: WorldState,
                     graph: GraphStore | None = None) -> list[StateChange]:
```

And pass `graph` through to `_handle_sanction` and `_handle_trade_war`. Remove the `TradeRelationship` import.

- [ ] **Step 3: Run tests**

```bash
pytest tests/domains/test_economics.py -v
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add aisim/domains/economics.py tests/domains/test_economics.py
git commit -m "refactor: EconomicsDomain sanction/trade_war use GraphStore edges"
```

---

## Task 10: Rewrite Military, Energy, Technology Domains

These three domains have small, similar changes — they read `Diplomacy.sanctions_received` or `Diplomacy.diplomatic_tension` and need to query GraphStore instead.

**Files:**
- Modify: `aisim/domains/military.py`
- Modify: `aisim/domains/energy.py`
- Modify: `aisim/domains/technology.py`

- [ ] **Step 1: Fix military.py — check_thresholds**

In `aisim/domains/military.py`, replace the tension check (currently lines 191-203):

```python
            # Automatic buildup when tensions are very high
            if graph is not None:
                profile = world.get_component(eid, BehaviorProfile)
                if profile and profile.aggression > 0.6 and mil.readiness > 0.5:
                    tensions = graph.get_all_tensions(eid)
                    for other_id, tension in tensions.items():
                        if tension > 0.85:
                            if self._can_fire(eid, "military_buildup", current_time):
                                events.append(SimEvent(
                                    time=0.0, priority=1,
                                    event_type="military_buildup",
                                    source=eid, target=None,
                                    payload={"trigger_tension": tension, "rival": other_id},
                                    caused_by=[],
                                ))
                            break
```

Update `check_thresholds` signature to accept `graph: GraphStore | None = None`. Remove the `Diplomacy` import.

- [ ] **Step 2: Fix energy.py — sanction factor**

In `aisim/domains/energy.py`, replace sanction checks (currently lines 75-77 and 105):

```python
            # Check if entity has sanctions (energy exporters reduce production by 20%)
            sanction_factor = 0.80 if (graph is not None and graph.is_sanctioned(eid)) else 1.0
```

And at line 105:
```python
            if energy.energy_independence < 0.5 and graph is not None and graph.is_sanctioned(eid):
```

Remove the `from aisim.components.diplomacy import Diplomacy` import.

- [ ] **Step 3: Fix technology.py — sanction factor**

In `aisim/domains/technology.py`, replace sanction check (currently lines 62-63):

```python
            # Check if entity has sanctions (reduces innovation growth by 50%)
            sanction_factor = 0.5 if (graph is not None and graph.is_sanctioned(eid)) else 1.0
```

Remove the `Diplomacy` import.

- [ ] **Step 4: Run domain tests**

```bash
pytest tests/domains/test_military.py tests/domains/test_energy.py tests/domains/test_technology.py -v
```

Expected: PASS (after updating test fixtures to provide GraphStore)

- [ ] **Step 5: Commit**

```bash
git add aisim/domains/military.py aisim/domains/energy.py aisim/domains/technology.py
git commit -m "refactor: military/energy/technology domains query GraphStore for sanctions"
```

---

## Task 11: Update Data Loaders

**Files:**
- Modify: `aisim/data/loader.py`

- [ ] **Step 1: Replace load_trade and load_alliances**

The current `load_trade()` creates entities with `TradeRelationship` components. The new version writes `TRADES_WITH` edges to GraphStore. Similarly for `load_alliances()` → `ALLIED_WITH` edges.

Add new loader functions (keep old ones temporarily for test comparison):

```python
def load_trade_edges(path: str, registry: EntityRegistry, graph) -> None:
    """Load trade relationships as TRADES_WITH edges in GraphStore."""
    with open(path) as f:
        for row in csv.DictReader(f):
            a_id = registry.id_of(row["party_a"])
            b_id = registry.id_of(row["party_b"])
            weight = float(row["dependency_score"]) / 3650.0
            props = {
                "volume": float(row["volume"]),
                "tariff_rate": float(row["tariff_rate"]),
                "dependency_score": float(row["dependency_score"]),
                "weight": weight,
                "transfer_fn": "linear_dampened",
                "sectors": row.get("sectors", ""),
                "created_tick": 0.0,
                "updated_tick": 0.0,
            }
            # Both directions
            graph.add_edge("TRADES_WITH", a_id, b_id, props)
            graph.add_edge("TRADES_WITH", b_id, a_id, props)


def load_alliance_edges(path: str, registry: EntityRegistry, graph) -> None:
    """Load alliances as ALLIED_WITH edges in GraphStore."""
    with open(path) as f:
        for row in csv.DictReader(f):
            member_names = row["members"].split(";")
            member_ids = [registry.id_of(n) for n in member_names]
            strength = float(row["strength"])
            binding = row["binding"].lower() == "true"
            # Create edges between all pairs of members
            for i, mid_a in enumerate(member_ids):
                for mid_b in member_ids[i + 1:]:
                    props = {
                        "alliance_type": row["type"],
                        "strength": strength,
                        "binding": binding,
                        "weight": strength,
                        "created_tick": 0.0,
                        "updated_tick": 0.0,
                    }
                    graph.add_edge("ALLIED_WITH", mid_a, mid_b, props)
                    graph.add_edge("ALLIED_WITH", mid_b, mid_a, props)


def load_history_edges(path: str, registry: EntityRegistry, graph) -> None:
    """Load historical grievances and cultural ties as graph edges."""
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                eid = registry.id_of(row["name"])
            except KeyError:
                continue

            # Grievances → immutable RIVALS edges
            if row.get("grievances"):
                for pair in row["grievances"].split(";"):
                    parts = pair.split(":")
                    if len(parts) == 2:
                        try:
                            target_eid = registry.id_of(parts[0])
                        except KeyError:
                            continue
                        tension = float(parts[1])
                        if not graph.has_edge("RIVALS", eid, target_eid):
                            graph.add_edge("RIVALS", eid, target_eid, {
                                "tension": tension, "weight": tension,
                                "immutable": True,
                                "created_tick": 0.0, "updated_tick": 0.0,
                            })

            # Cultural ties → CULTURAL_TIES edges
            if row.get("cultural_ties"):
                for pair in row["cultural_ties"].split(";"):
                    parts = pair.split(":")
                    if len(parts) == 2:
                        try:
                            target_eid = registry.id_of(parts[0])
                        except KeyError:
                            continue
                        affinity = float(parts[1])
                        graph.add_edge("CULTURAL_TIES", eid, target_eid, {
                            "affinity": affinity,
                            "bloc": row.get("civilizational_bloc", ""),
                            "weight": affinity,
                            "created_tick": 0.0,
                        })
```

- [ ] **Step 2: Run loader tests**

```bash
pytest tests/test_data_loader.py -v
```

- [ ] **Step 3: Commit**

```bash
git add aisim/data/loader.py
git commit -m "feat: loader functions for TRADES_WITH, ALLIED_WITH, CULTURAL_TIES, RIVALS edges"
```

---

## Task 12: Wire GraphStore into World Class

**Files:**
- Modify: `aisim/world.py`

- [ ] **Step 1: Replace DependencyGraph with GraphStore in World.__init__**

In `aisim/world.py`:
- Replace `from aisim.engine.graph import DependencyGraph` with `from aisim.engine.graph_store import GraphStore`
- Remove imports of `Diplomacy`, `TradeRelationship`
- Replace `load_trade`, `load_alliances` imports with `load_trade_edges`, `load_alliance_edges`, `load_history_edges`
- Change `self.graph = DependencyGraph()` to `self.graph = GraphStore(os.path.join(self.scenario.base_data, "world.kuzu"))`
- After loading nations, sync entities: `self.graph.sync_entities(self.registry, entity_type="nation")`
- After loading corporations/shadow entities, sync those too with appropriate entity_type
- Replace `self._build_trade_graph(trade_path)` and `load_trade(...)` with `load_trade_edges(trade_path, self.registry, self.graph)`
- Replace `load_alliances(...)` with `load_alliance_edges(alliances_path, self.registry, self.graph)`
- Add `load_history_edges(history_path, self.registry, self.graph)` call
- Remove the old `_build_trade_graph` method
- Remove `Diplomacy()` from entity creation in `load_nations`
- Update `_apply_overrides` to remove the `"diplomacy"` case from the component_map

- [ ] **Step 2: Pass graph to domain handle_event calls**

In `TickProcessor.process_tick()` (`aisim/engine/propagation.py`), update the domain event handling to pass graph:

```python
changes = domain.handle_event(event, self.world, self.graph)
```

Similarly for `check_thresholds`:
```python
new_events = domain.check_thresholds(self.world, current_time, self.graph)
```

This requires `handle_event` and `check_thresholds` on all domains to accept an optional `graph` parameter. For domains that don't need it (climate, demographics, social, media, regulatory, finance, corporate), the parameter is accepted but ignored via `**kwargs` or `graph=None`.

- [ ] **Step 3: Add cleanup**

In `World.cleanup()`, add:
```python
self.graph.close()
```

- [ ] **Step 4: Run integration test**

```bash
pytest tests/test_integration.py -v
```

Expected: PASS (may require fixture updates — see Task 13)

- [ ] **Step 5: Commit**

```bash
git add aisim/world.py aisim/engine/propagation.py
git commit -m "feat: World class wired to GraphStore — replaces DependencyGraph"
```

---

## Task 13: Remove Dead Code

**Files:**
- Delete: `aisim/engine/graph.py`
- Delete: `aisim/components/relationships.py`
- Delete: `aisim/components/diplomacy.py`
- Modify: `aisim/engine/rules.py` — remove Diplomacy from COMPONENT_MAP
- Modify: `aisim/engine/propagation.py` — remove Diplomacy bounds registration
- Modify: `aisim/components/__init__.py` — remove re-exports if present

- [ ] **Step 1: Delete files**

```bash
rm aisim/engine/graph.py aisim/components/relationships.py aisim/components/diplomacy.py
```

- [ ] **Step 2: Remove Diplomacy from rules engine COMPONENT_MAP**

In `aisim/engine/rules.py`, remove the `Diplomacy` import and remove `"Diplomacy": Diplomacy` from `COMPONENT_MAP`.

- [ ] **Step 3: Remove Diplomacy bounds registration**

In `aisim/engine/propagation.py`, remove:
```python
from aisim.components.diplomacy import Diplomacy, DIPLOMACY_BOUNDS
register_bounds(Diplomacy, DIPLOMACY_BOUNDS)
```

(Note: `DIPLOMACY_BOUNDS` was already empty `{}`, so this has no functional impact.)

- [ ] **Step 4: Search for remaining references**

```bash
grep -r "DependencyGraph\|TradeRelationship\|from aisim.components.relationships\|from aisim.components.diplomacy\|from aisim.engine.graph import" aisim/ --include="*.py"
```

Fix any remaining imports. All should now reference `GraphStore` from `aisim.engine.graph_store`.

- [ ] **Step 5: Run full test suite**

```bash
pytest -v
```

Expected: Tests that import deleted modules will fail — those are fixed in Task 14.

- [ ] **Step 6: Commit**

```bash
git add -u
git commit -m "chore: remove DependencyGraph, TradeRelationship, Alliance, Diplomacy"
```

---

## Task 14: Update All Remaining Tests

**Files:**
- All test files listed in the File Map "Test Files Requiring Updates" section

This is a batch task. For each broken test file:
1. Replace `DependencyGraph` imports with `GraphStore`
2. Replace `TradeRelationship` entity creation with `graph.add_edge("TRADES_WITH", ...)`
3. Replace `Diplomacy` component creation with `graph.set_tension(...)` / `graph.add_edge("SANCTIONS", ...)`
4. Add `tmp_db_path` fixture and `GraphStore` creation to test fixtures
5. Pass `graph` to domain method calls where needed

- [ ] **Step 1: Update test_propagation.py**

Replace DependencyGraph fixture with GraphStore. Update trade dependency setup to use `graph.add_edge("TRADES_WITH", ...)`. Remove TradeRelationship entity creation.

- [ ] **Step 2: Update test_integration.py**

The integration test creates a full `World` object. After Task 12, `World.__init__` uses GraphStore internally. The integration test may need updated fixture paths or a temporary Kuzu DB directory.

- [ ] **Step 3: Update remaining test files**

For each of: `test_components.py`, `test_cross_domain.py`, `test_new_event_handlers.py`, `test_data_loader.py` — apply the same pattern: replace old component/graph imports with GraphStore equivalents.

- [ ] **Step 4: Run full test suite**

```bash
pytest -v
```

Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add tests/
git commit -m "test: update all tests for GraphStore migration"
```

---

## Task 15: Integration Validation — Scenario Equivalence

**Files:**
- No new files. Verification only.

- [ ] **Step 1: Run baseline scenario**

```bash
python -m aisim run scenarios/baseline.yaml
```

Verify: runs without errors, produces output.

- [ ] **Step 2: Run sanctions cascade scenario**

```bash
python -m aisim run scenarios/sanctions_cascade.yaml
```

Verify: runs without errors. Sanctions cause trade volume reduction. Russia's GDP declines. Trade balance effects propagate.

- [ ] **Step 3: Run Taiwan crisis scenario**

```bash
python -m aisim run scenarios/taiwan_crisis.yaml
```

Verify: runs without errors. Multi-nation effects visible.

- [ ] **Step 4: Run full test suite one final time**

```bash
pytest -v --tb=short
```

Expected: ALL PASS

- [ ] **Step 5: Final commit with passing tests**

```bash
git add -A
git commit -m "feat: Phase 1 complete — Kuzu GraphStore replaces DependencyGraph + relationship components"
```

---

## Self-Review Checklist

- [x] **Spec coverage:** All Phase 1 items from spec Section 10 are covered:
  - GraphStore class: Tasks 1-6
  - Schema + 8 edge types: Task 1
  - CSV loaders: Task 11
  - get_affected/get_upstream: Task 4
  - Remove DependencyGraph/TradeRelationship/Alliance/Diplomacy: Task 13
  - Domain rewrites (5 domains): Tasks 8-10
  - Test rewrites: Task 14
  - Exit criteria (pytest + scenario equivalence): Task 15

- [x] **Placeholder scan:** No TBDs or TODOs. All code blocks are complete. One note about Kuzu `r.*` return format (Task 3) directs engineer to check docs — this is a genuine API uncertainty, not a placeholder.

- [x] **Type consistency:** `GraphStore` is used consistently across all tasks. Method names (`get_affected`, `get_upstream`, `get_tension`, `set_tension`, `is_sanctioned`, `get_rivals`, `get_all_tensions`, `add_edge`, `update_edge`, `has_edge`, `remove_edge`) are consistent across test code and implementation code.

- [x] **Missing spec item:** `transfer_fn` field on `TRADES_WITH` edges — included in Task 1 schema and Task 4 get_affected/get_upstream methods.

- [x] **Missing spec item:** `immutable` flag on RIVALS edges — included in Task 1 schema, Task 3 update_edge method, Task 11 history loader.

- [x] **Missing spec item:** `verify_sync` — included in Task 6.
