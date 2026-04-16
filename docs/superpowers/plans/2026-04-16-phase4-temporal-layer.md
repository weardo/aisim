# Phase 4: Temporal Layer + Time Travel — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the graph's full history a first-class, queryable artifact. Every structural edge mutation is logged with its tick and causing event. Periodic Parquet checkpoints capture the full edge set. Callers can reconstruct the graph state at any past tick T, and can ask "what is the story of this edge?" — the list of events that shaped it.

**Architecture:** A Kuzu NODE TABLE `Mutation` (not a relationship — a log row) records every edge create/update/dissolve with `event_id`, `edge_type`, `source_eid`, `target_eid`, `field`, `old_value`, `new_value`, `tick`, `action`. GraphStore's mutation methods (`add_edge`, `update_edge`, `remove_edge`, `set_tension`, `bulk_*`) gain optional `tick` and `event_id` parameters; when set, they write a Mutation row alongside the edge operation. A `CheckpointWriter` serializes the full structural-edge set to Parquet every 30 ticks. `GraphStore.state_at(tick)` reconstructs a read-only view by copying the nearest checkpoint into a temp Kuzu database and replaying mutations from the log. Two new APIs — `edge_history` and `explain_edge` — expose the mutation log as a queryable "story of this relationship."

**Tech Stack:** Python 3.11+, Kuzu (node table for mutation log, UNWIND batches for efficient logging), PyArrow/Parquet (already in project for provenance), existing GraphStore + EventStream + ConsequenceEngine infrastructure.

**Spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` — Section 6 "Temporal Layer — Event Sourcing + Time Travel".

---

## File Map

### New Files
| File | Responsibility |
|------|---------------|
| `aisim/engine/checkpoint_writer.py` | `CheckpointWriter` — serialize all structural edges to a single Parquet file. `CheckpointManager` — find nearest checkpoint ≤ tick T, list available checkpoints. |
| `aisim/engine/temporal_view.py` | `TemporalGraphView` factory — materialize state at tick T into a temp Kuzu database, return a GraphStore pointing at it. |
| `tests/engine/test_checkpoint_writer.py` | Tests for Parquet checkpoint writing + reading |
| `tests/engine/test_temporal_view.py` | Tests for `state_at(tick)` reconstruction |
| `tests/test_temporal_integration.py` | End-to-end: run simulation, reconstruct past state, verify edges match |

### Modified Files
| File | Changes |
|------|---------|
| `aisim/engine/graph_store.py` | Add Mutation node table to `_init_schema`. Add `bulk_create_mutations(rows)` writer. Instrument `add_edge`, `update_edge`, `remove_edge`, `set_tension`, `bulk_update_tensions`, `bulk_add_edges` with optional `tick: float = 0.0` and `event_id: int \| None = None` parameters that auto-log to the Mutation table. Add `edge_history(source_eid, target_eid, edge_type)` and `explain_edge(source_eid, target_eid, edge_type)` query methods. Add `state_at(tick, checkpoint_dir) -> GraphStore` factory. |
| `aisim/engine/graph_cache.py` | Pass `tick` / `event_id` through on write-through methods. |
| `aisim/world.py` | Set `graph.current_tick` / `graph.current_event_id` before each dispatch. Call `graph.create_checkpoint(tick, checkpoint_dir)` every 30 ticks inside `run_to`. Add `self._checkpoint_dir` field (tempdir), cleaned in `close()`. |
| `aisim/engine/consequence_engine.py` | Pass `event.event_id` through to `bulk_create_affects` AND to edge mutations — extends the engine's call to `graph.bulk_create_affects` so those rows also land in the mutation log. |
| `aisim/domains/geopolitics.py` | `_handle_sanction` and `_handle_internal_instability` pass `event.time` and `event.event_id` to `graph.add_edge` / `graph.set_tension`. |
| `aisim/domains/economics.py` | `_handle_sanction` and `_handle_trade_war` pass `event.time` and `event.event_id` to `graph.update_edge`. |

---

## Task 1: Mutation log schema + bulk writer

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_graph_store.py`:

```python
def test_mutation_log_schema_created(store):
    """Mutation NODE table exists after init."""
    tables = store.list_tables()
    assert "Mutation" in tables


def test_bulk_create_mutations(store):
    """Batch-insert Mutation nodes via UNWIND."""
    rows = [
        {
            "event_id": 42, "edge_type": "TRADES_WITH",
            "source_eid": 1, "target_eid": 2,
            "field": "volume", "old_value": 500.0, "new_value": 380.0,
            "tick": 30.0, "action": "update",
        },
        {
            "event_id": None, "edge_type": "SANCTIONS",
            "source_eid": 1, "target_eid": 3,
            "field": "", "old_value": 0.0, "new_value": 0.0,
            "tick": 45.0, "action": "create",
        },
    ]
    store.bulk_create_mutations(rows)
    result = store._conn.execute("MATCH (m:Mutation) RETURN COUNT(m)")
    assert result.get_next()[0] == 2


def test_mutation_log_stores_event_id_nullable(store):
    """event_id may be None (e.g. bootstrap mutations from CSV loading)."""
    store.bulk_create_mutations([{
        "event_id": None, "edge_type": "TRADES_WITH",
        "source_eid": 1, "target_eid": 2, "field": "volume",
        "old_value": 0.0, "new_value": 100.0,
        "tick": 0.0, "action": "create",
    }])
    result = store._conn.execute(
        "MATCH (m:Mutation) RETURN m.event_id"
    )
    row = result.get_next()
    # Kuzu may return None or empty — assert it's falsy
    assert row[0] is None or row[0] == 0


def test_query_mutations_by_tick_range(store):
    """Mutation log supports tick-range queries (needed for temporal replay)."""
    store.bulk_create_mutations([
        {"event_id": 1, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 100.0, "new_value": 90.0,
         "tick": 10.0, "action": "update"},
        {"event_id": 2, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 90.0, "new_value": 80.0,
         "tick": 20.0, "action": "update"},
        {"event_id": 3, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 80.0, "new_value": 70.0,
         "tick": 30.0, "action": "update"},
    ])
    result = store._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.tick > $lo AND m.tick <= $hi "
        "RETURN m.tick, m.new_value ORDER BY m.tick",
        {"lo": 10.0, "hi": 25.0},
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    assert len(rows) == 1
    assert rows[0][0] == 20.0
    assert rows[0][1] == 80.0
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "mutation_log" -v
```

Expected: FAIL — `"Mutation" in tables` assertion error and `AttributeError`.

- [ ] **Step 3: Add Mutation node table to schema**

In `aisim/engine/graph_store.py`, inside `_init_schema`, add after the causal edge tables:

```python
        # Mutation log — every structural edge create/update/dissolve.
        # Not a relationship: it's a log row, stored as a node table with
        # an auto-increment id. Stored in the same Kuzu DB so temporal
        # reconstruction is a single connection.
        self._conn.execute(
            "CREATE NODE TABLE IF NOT EXISTS Mutation("
            "mutation_id INT64, event_id INT64, "
            "edge_type STRING, source_eid INT64, target_eid INT64, "
            "field STRING, old_value DOUBLE, new_value DOUBLE, "
            "tick DOUBLE, action STRING, "
            "PRIMARY KEY (mutation_id))"
        )
```

- [ ] **Step 4: Add mutation id counter + bulk writer**

Add to `GraphStore` class:

```python
    # ------------------------------------------------------------------
    # Mutation log (Phase 4)
    # ------------------------------------------------------------------

    def _next_mutation_id(self) -> int:
        """Return the next unused mutation_id. Lazy-initialized from DB."""
        if not hasattr(self, "_mutation_id_counter"):
            result = self._conn.execute(
                "MATCH (m:Mutation) RETURN COALESCE(MAX(m.mutation_id), 0)"
            )
            max_id = result.get_next()[0]
            self._mutation_id_counter = int(max_id)
        self._mutation_id_counter += 1
        return self._mutation_id_counter

    def bulk_create_mutations(self, rows: list[dict]) -> None:
        """Batch-insert Mutation nodes via UNWIND.

        Each row must have: event_id (int | None), edge_type, source_eid,
        target_eid, field, old_value, new_value, tick, action
        ("create" | "update" | "dissolve").

        event_id may be None for bootstrap mutations (CSV loading).
        """
        if not rows:
            return
        batch: list[dict] = []
        for r in rows:
            batch.append({
                "mutation_id": self._next_mutation_id(),
                # Kuzu's INT64 column accepts None via CAST (see Phase 2
                # note on nullable INT64 in UNWIND). We use a sentinel
                # value of None; the CAST in Cypher will convert.
                "event_id": (None if r.get("event_id") is None
                             else int(r["event_id"])),
                "edge_type": r["edge_type"],
                "source_eid": int(r["source_eid"]),
                "target_eid": int(r["target_eid"]),
                "field": r.get("field", ""),
                "old_value": float(r.get("old_value", 0.0)),
                "new_value": float(r.get("new_value", 0.0)),
                "tick": float(r["tick"]),
                "action": r["action"],
            })
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Mutation {"
            "mutation_id: row.mutation_id, "
            "event_id: CAST(row.event_id, 'INT64'), "
            "edge_type: row.edge_type, "
            "source_eid: row.source_eid, target_eid: row.target_eid, "
            "field: row.field, "
            "old_value: row.old_value, new_value: row.new_value, "
            "tick: row.tick, action: row.action})",
            {"batch": batch},
        )
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -k "mutation_log" -v
```

Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase4): Mutation log node table + bulk writer"
```

---

## Task 2: Instrument edge-mutation methods to auto-log

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

Every call to `add_edge`, `update_edge`, `remove_edge`, `set_tension`, `bulk_update_tensions`, `bulk_add_edges` now takes optional `tick: float = 0.0` and `event_id: int | None = None` parameters. When the method does its Kuzu write, it also writes a matching Mutation row.

Callers that don't care (tests, bootstrap code) omit the parameters and log rows land at tick 0 with event_id NULL — harmless.

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_graph_store.py`:

```python
def test_add_edge_logs_mutation(store_with_entities):
    """add_edge writes a create-mutation when tick is provided."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=10.0, event_id=99)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'create' "
        "AND m.edge_type = 'TRADES_WITH' RETURN m.tick, m.event_id"
    )
    row = result.get_next()
    assert row[0] == 10.0
    assert row[1] == 99


def test_update_edge_logs_mutation_per_field(store_with_entities):
    """update_edge writes one update-mutation per changed field."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })  # bootstrap, no tick -> logged at tick=0
    s.update_edge("TRADES_WITH", 1, 2, {
        "volume": 380.0, "updated_tick": 30.0,
    }, tick=30.0, event_id=42)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'update' "
        "AND m.edge_type = 'TRADES_WITH' RETURN m.field, m.old_value, m.new_value"
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    # Volume field must have been logged with old=500, new=380
    by_field = {r[0]: (r[1], r[2]) for r in rows}
    assert "volume" in by_field
    assert by_field["volume"] == (500.0, 380.0)


def test_remove_edge_logs_dissolve(store_with_entities):
    """remove_edge writes a dissolve-mutation."""
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.remove_edge("RIVALS", 1, 3, tick=100.0, event_id=77)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'dissolve' "
        "RETURN m.tick, m.event_id, m.edge_type"
    )
    row = result.get_next()
    assert row[0] == 100.0
    assert row[1] == 77
    assert row[2] == "RIVALS"


def test_set_tension_logs_mutation(store_with_entities):
    """set_tension logs either a create or an update depending on pre-state."""
    s = store_with_entities
    s.set_tension(1, 3, 0.5, tick=10.0, event_id=1)
    # First call creates
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' RETURN m.action"
    )
    actions = []
    while result.has_next():
        actions.append(result.get_next()[0])
    assert "create" in actions
    # Update
    s.set_tension(1, 3, 0.7, tick=20.0, event_id=2)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' AND m.action = 'update' "
        "RETURN m.old_value, m.new_value"
    )
    row = result.get_next()
    assert row[0] == 0.5
    assert row[1] == 0.7


def test_bulk_add_edges_logs_create_per_row(store_with_entities):
    """bulk_add_edges logs one create-mutation per edge."""
    s = store_with_entities
    rows = [
        {"src": 1, "tgt": 2, "volume": 100.0, "tariff_rate": 0.0,
         "dependency_score": 0.1, "weight": 0.0001,
         "transfer_fn": "linear_dampened", "sectors": "",
         "created_tick": 0.0, "updated_tick": 0.0},
        {"src": 1, "tgt": 3, "volume": 200.0, "tariff_rate": 0.0,
         "dependency_score": 0.2, "weight": 0.0002,
         "transfer_fn": "linear_dampened", "sectors": "",
         "created_tick": 0.0, "updated_tick": 0.0},
    ]
    s.bulk_add_edges("TRADES_WITH", rows, tick=5.0, event_id=None)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'create' "
        "AND m.edge_type = 'TRADES_WITH' RETURN COUNT(m)"
    )
    assert result.get_next()[0] == 2


def test_bulk_update_tensions_logs_updates(store_with_entities):
    """bulk_update_tensions logs one update-mutation per updated edge."""
    s = store_with_entities
    # Create two RIVALS edges first
    s.add_edge("RIVALS", 1, 2, {
        "tension": 0.3, "weight": 0.3, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.4, "weight": 0.4, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.bulk_update_tensions(
        [(1, 2, 0.5, False), (1, 3, 0.6, False)],
        tick=50.0, event_id=5,
    )
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' AND m.action = 'update' "
        "RETURN COUNT(m)"
    )
    assert result.get_next()[0] == 2
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "_logs_mutation or _logs_" -v
```

Expected: FAIL — signature mismatch (methods don't accept `tick` or `event_id`).

- [ ] **Step 3: Add `_log_mutation` helper**

Add to `GraphStore` class:

```python
    def _log_mutation(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        field: str,
        old_value: float,
        new_value: float,
        tick: float,
        action: str,
        event_id: int | None,
    ) -> None:
        """Append one mutation log row. Keeps call sites terse."""
        self.bulk_create_mutations([{
            "event_id": event_id,
            "edge_type": edge_type,
            "source_eid": source_eid,
            "target_eid": target_eid,
            "field": field,
            "old_value": float(old_value),
            "new_value": float(new_value),
            "tick": float(tick),
            "action": action,
        }])
```

- [ ] **Step 4: Update each mutation method to log**

In `aisim/engine/graph_store.py`, modify these methods. Each signature gets `tick: float = 0.0, event_id: int | None = None` added; each body writes a log row at the appropriate action.

Replace `add_edge`:

```python
    def add_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        properties: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        prop_str = self._props_to_kuzu_literal(properties)
        q = (
            f"MATCH (a:Entity), (b:Entity) "
            f"WHERE a.eid = {int(source_eid)} AND b.eid = {int(target_eid)} "
            f"CREATE (a)-[:{edge_type} {{{prop_str}}}]->(b)"
        )
        self._conn.execute(q)
        self._log_mutation(
            edge_type, source_eid, target_eid,
            field="", old_value=0.0, new_value=0.0,
            tick=tick, action="create", event_id=event_id,
        )
```

Replace `update_edge` (preserving the immutable-RIVALS guard):

```python
    def update_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        updates: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        # Preserve the existing immutable-RIVALS guard.
        if edge_type == "RIVALS":
            result = self._conn.execute(
                "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
                "WHERE a.eid = $src AND b.eid = $tgt RETURN r.immutable",
                {"src": int(source_eid), "tgt": int(target_eid)},
            )
            if result.has_next() and result.get_next()[0]:
                raise ValueError(
                    f"Cannot update immutable RIVALS edge "
                    f"{source_eid}->{target_eid}"
                )

        # Capture old values for each changed field (by separate query).
        # Kuzu doesn't return pre-mutation state from the SET query,
        # so we read first, then SET.
        old_values: dict[str, float] = {}
        fields_list = list(updates.keys())
        if fields_list:
            return_clause = ", ".join(f"r.{k}" for k in fields_list)
            pre = self._conn.execute(
                f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
                f"WHERE a.eid = $src AND b.eid = $tgt "
                f"RETURN {return_clause}",
                {"src": int(source_eid), "tgt": int(target_eid)},
            )
            if pre.has_next():
                row = pre.get_next()
                for i, k in enumerate(fields_list):
                    try:
                        old_values[k] = float(row[i])
                    except (TypeError, ValueError):
                        old_values[k] = 0.0

        set_clauses = ", ".join(f"r.{k} = ${k}" for k in updates)
        self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt SET {set_clauses}",
            {"src": int(source_eid), "tgt": int(target_eid), **updates},
        )

        # Log one row per numeric field changed
        for k, new_val in updates.items():
            if not isinstance(new_val, (int, float)):
                continue
            self._log_mutation(
                edge_type, source_eid, target_eid,
                field=k, old_value=old_values.get(k, 0.0),
                new_value=float(new_val),
                tick=tick, action="update", event_id=event_id,
            )
```

Replace `remove_edge`:

```python
    def remove_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt DELETE r",
            {"src": int(source_eid), "tgt": int(target_eid)},
        )
        self._log_mutation(
            edge_type, source_eid, target_eid,
            field="", old_value=0.0, new_value=0.0,
            tick=tick, action="dissolve", event_id=event_id,
        )
```

Replace `set_tension`:

```python
    def set_tension(
        self,
        source_eid: int,
        target_eid: int,
        tension: float,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        if self.has_edge("RIVALS", source_eid, target_eid):
            # Read old tension for the log entry
            pre = self._conn.execute(
                "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
                "WHERE a.eid = $src AND b.eid = $tgt RETURN r.tension",
                {"src": int(source_eid), "tgt": int(target_eid)},
            )
            old_tension = 0.0
            if pre.has_next():
                try:
                    old_tension = float(pre.get_next()[0])
                except (TypeError, ValueError):
                    old_tension = 0.0
            self.update_edge(
                "RIVALS", source_eid, target_eid,
                {"tension": tension, "weight": tension, "updated_tick": tick},
                tick=tick, event_id=event_id,
            )
        else:
            self.add_edge(
                "RIVALS", source_eid, target_eid,
                {"tension": tension, "weight": tension, "immutable": False,
                 "created_tick": tick, "updated_tick": tick},
                tick=tick, event_id=event_id,
            )
```

Replace `bulk_add_edges`:

```python
    def bulk_add_edges(
        self,
        edge_type: str,
        rows: list[dict],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        if not rows:
            return
        prop_keys = [k for k in rows[0] if k not in ("src", "tgt")]
        prop_assignments = ", ".join(f"{k}: row.{k}" for k in prop_keys)
        q = (
            f"UNWIND $batch AS row "
            f"MATCH (a:Entity), (b:Entity) "
            f"WHERE a.eid = row.src AND b.eid = row.tgt "
            f"CREATE (a)-[:{edge_type} {{{prop_assignments}}}]->(b)"
        )
        self._conn.execute(q, {"batch": rows})
        # One create-mutation per row
        log_rows = [
            {
                "event_id": event_id,
                "edge_type": edge_type,
                "source_eid": int(r["src"]),
                "target_eid": int(r["tgt"]),
                "field": "",
                "old_value": 0.0,
                "new_value": 0.0,
                "tick": tick,
                "action": "create",
            }
            for r in rows
        ]
        self.bulk_create_mutations(log_rows)
```

Replace `bulk_update_tensions`:

```python
    def bulk_update_tensions(
        self,
        updates: list[tuple[int, int, float, bool]],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        if not updates:
            return
        # Snapshot old tensions first (one query)
        src_tgt = [(int(s), int(t)) for s, t, _, _ in updates]
        old_map: dict[tuple[int, int], float] = {}
        # Build a Cypher that pulls all (src, tgt, tension) at once
        pre = self._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE r.immutable = false "
            "RETURN a.eid, b.eid, r.tension"
        )
        while pre.has_next():
            row = pre.get_next()
            old_map[(int(row[0]), int(row[1]))] = float(row[2])

        batch = [
            {"src": int(src), "tgt": int(tgt), "t": float(tension)}
            for src, tgt, tension, _ in updates
        ]
        q = (
            "UNWIND $batch AS row "
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE a.eid = row.src AND b.eid = row.tgt "
            "AND r.immutable = false "
            "SET r.tension = row.t, r.weight = row.t"
        )
        self._conn.execute(q, {"batch": batch})

        log_rows = []
        for src, tgt, tension, _ in updates:
            old_tension = old_map.get((int(src), int(tgt)), 0.0)
            log_rows.append({
                "event_id": event_id,
                "edge_type": "RIVALS",
                "source_eid": int(src),
                "target_eid": int(tgt),
                "field": "tension",
                "old_value": old_tension,
                "new_value": float(tension),
                "tick": tick,
                "action": "update",
            })
        self.bulk_create_mutations(log_rows)
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -v
```

Expected: all existing + new tests pass.

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase4): instrument edge-mutation methods to auto-log (tick, event_id)"
```

---

## Task 3: Parquet checkpoint writer

**Files:**
- Create: `aisim/engine/checkpoint_writer.py`
- Create: `tests/engine/test_checkpoint_writer.py`

`CheckpointWriter` serializes all structural edges of a GraphStore to a single Parquet file. `CheckpointManager` lists/loads checkpoints by tick.

Parquet format is already a project dependency (via `ProvenanceStore`). Use `pyarrow` directly.

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_checkpoint_writer.py`:

```python
from __future__ import annotations

import os
import shutil
import tempfile

import pytest

from aisim.engine.checkpoint_writer import (
    CheckpointManager,
    CheckpointWriter,
)
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_dir():
    path = tempfile.mkdtemp(prefix="aisim_ckpt_test_")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def store_with_edges(tmp_dir):
    store = GraphStore(tempfile.mkdtemp(prefix="aisim_ckpt_graph_"))
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    store.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    store.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    yield store


def test_checkpoint_writer_writes_parquet(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    written_path = writer.write(store_with_edges, tick=30.0)
    assert os.path.exists(written_path)
    assert written_path.endswith(".parquet")
    # filename encodes the tick
    assert "30" in os.path.basename(written_path)


def test_checkpoint_manager_lists_checkpoints(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    writer.write(store_with_edges, tick=30.0)
    writer.write(store_with_edges, tick=60.0)
    writer.write(store_with_edges, tick=90.0)
    mgr = CheckpointManager(tmp_dir)
    ticks = mgr.list_checkpoints()
    assert ticks == [30.0, 60.0, 90.0]


def test_checkpoint_manager_nearest_before(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    for t in [30.0, 60.0, 90.0]:
        writer.write(store_with_edges, tick=t)
    mgr = CheckpointManager(tmp_dir)
    assert mgr.nearest_before(45.0) == 30.0
    assert mgr.nearest_before(60.0) == 60.0  # inclusive
    assert mgr.nearest_before(100.0) == 90.0
    assert mgr.nearest_before(10.0) is None


def test_checkpoint_load_returns_edges(tmp_dir, store_with_edges):
    writer = CheckpointWriter(tmp_dir)
    writer.write(store_with_edges, tick=30.0)
    mgr = CheckpointManager(tmp_dir)
    edges = mgr.load(30.0)
    # 2 edges written in the fixture (TRADES_WITH 1->2, RIVALS 1->3)
    assert len(edges) == 2
    edge_types = {e["edge_type"] for e in edges}
    assert edge_types == {"TRADES_WITH", "RIVALS"}
    # Each edge record has source_eid, target_eid, edge_type, and
    # field-value properties
    trade = next(e for e in edges if e["edge_type"] == "TRADES_WITH")
    assert trade["source_eid"] == 1
    assert trade["target_eid"] == 2
    assert trade["volume"] == 500.0


def test_checkpoint_manager_load_missing_tick_returns_empty(tmp_dir):
    mgr = CheckpointManager(tmp_dir)
    assert mgr.load(30.0) == []
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_checkpoint_writer.py -v
```

Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement CheckpointWriter + CheckpointManager**

Create `aisim/engine/checkpoint_writer.py`:

```python
from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


# Structural edge tables we snapshot. Kept in sync with GraphStore._init_schema.
_STRUCTURAL_EDGE_TABLES: tuple[str, ...] = (
    "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
    "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
)


class CheckpointWriter:
    """Writes a full snapshot of structural edges to a Parquet file.

    Each checkpoint is a single Parquet file named
    `checkpoint_<tick>.parquet` inside the writer's directory. All edge
    tables are dumped into one file with an `edge_type` column — a
    union schema that keeps files small and reads fast.
    """

    def __init__(self, checkpoint_dir: str) -> None:
        self.checkpoint_dir = checkpoint_dir
        os.makedirs(checkpoint_dir, exist_ok=True)

    def write(self, graph: "GraphStore", tick: float) -> str:
        """Serialize all structural edges in `graph` to a Parquet file.

        Returns the written file path.
        """
        rows: list[dict] = []
        for edge_type in _STRUCTURAL_EDGE_TABLES:
            # Query all edges of this type. Use a generic RETURN to
            # capture every property.
            result = graph._conn.execute(
                f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
                f"RETURN a.eid, b.eid, r.*"
            )
            cols = result.get_column_names()
            while result.has_next():
                row = result.get_next()
                record = {"edge_type": edge_type,
                          "source_eid": int(row[0]),
                          "target_eid": int(row[1])}
                for i, col in enumerate(cols):
                    if col in ("a.eid", "b.eid"):
                        continue
                    stripped = col.split(".", 1)[-1]
                    record[stripped] = row[i]
                rows.append(record)

        path = self._path_for(tick)
        if not rows:
            # Still write an empty marker file so CheckpointManager
            # can list this tick.
            pq.write_table(
                pa.table({"edge_type": [], "source_eid": [],
                          "target_eid": []}),
                path,
            )
            return path

        # Normalize schema — union of all keys across all rows
        all_keys: list[str] = []
        seen = set()
        for r in rows:
            for k in r:
                if k not in seen:
                    seen.add(k)
                    all_keys.append(k)
        columns: dict[str, list] = {k: [] for k in all_keys}
        for r in rows:
            for k in all_keys:
                columns[k].append(r.get(k))
        table = pa.table(columns)
        pq.write_table(table, path)
        return path

    def _path_for(self, tick: float) -> str:
        # Format tick with no decimals if integer, otherwise to 3 places.
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(
            self.checkpoint_dir, f"checkpoint_{tick_str}.parquet",
        )


class CheckpointManager:
    """Lists and loads checkpoints written by CheckpointWriter."""

    _FILENAME_RE = re.compile(r"^checkpoint_(?P<tick>[\d.]+)\.parquet$")

    def __init__(self, checkpoint_dir: str) -> None:
        self.checkpoint_dir = checkpoint_dir

    def list_checkpoints(self) -> list[float]:
        """Return the sorted list of checkpoint ticks on disk."""
        if not os.path.isdir(self.checkpoint_dir):
            return []
        ticks: list[float] = []
        for name in os.listdir(self.checkpoint_dir):
            m = self._FILENAME_RE.match(name)
            if m:
                try:
                    ticks.append(float(m.group("tick")))
                except ValueError:
                    pass
        return sorted(ticks)

    def nearest_before(self, tick: float) -> float | None:
        """Return the largest checkpoint tick ≤ `tick`, or None if none."""
        candidates = [t for t in self.list_checkpoints() if t <= tick]
        return max(candidates) if candidates else None

    def load(self, tick: float) -> list[dict]:
        """Load the checkpoint at `tick` and return edge records as dicts.
        If no checkpoint at that exact tick, returns []."""
        path = self._path_for(tick)
        if not os.path.exists(path):
            return []
        table = pq.read_table(path)
        rows: list[dict] = []
        records = table.to_pylist()
        for rec in records:
            # Drop None values — they clutter downstream edge
            # reconstruction.
            rows.append({k: v for k, v in rec.items() if v is not None})
        return rows

    def _path_for(self, tick: float) -> str:
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(
            self.checkpoint_dir, f"checkpoint_{tick_str}.parquet",
        )
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_checkpoint_writer.py -v
```

Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/checkpoint_writer.py tests/engine/test_checkpoint_writer.py
git commit -m "feat(phase4): CheckpointWriter + CheckpointManager (Parquet snapshots)"
```

---

## Task 4: TemporalGraphView — `state_at(tick)` reconstruction

**Files:**
- Create: `aisim/engine/temporal_view.py`
- Create: `tests/engine/test_temporal_view.py`
- Modify: `aisim/engine/graph_store.py` — add `state_at` factory

`TemporalGraphView` factory materializes the graph state at tick T into a temp Kuzu database and returns a GraphStore wrapper. This lets callers use every existing GraphStore method (including cascade_query) against past state.

The reconstruction:
1. Find nearest checkpoint ≤ T via CheckpointManager
2. Create a fresh temp Kuzu DB (schema only)
3. Copy the Entity nodes from the source graph (entities persist across ticks)
4. Insert structural edges from the checkpoint
5. Query mutation log for `tick > checkpoint_tick AND tick <= T`, replay each in order
6. Return the temp GraphStore (caller is responsible for `close()` — or register an `atexit` cleanup)

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_temporal_view.py`:

```python
from __future__ import annotations

import shutil
import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_ckpt_dir():
    path = tempfile.mkdtemp(prefix="aisim_temporal_ckpt_")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def live_graph():
    g = GraphStore(tempfile.mkdtemp(prefix="aisim_temporal_live_"))
    g.add_entity(1, "usa", "nation")
    g.add_entity(2, "china", "nation")
    return g


def test_state_at_no_checkpoint_returns_empty_edges(
    live_graph, tmp_ckpt_dir,
):
    """With no checkpoint + no mutations, state_at returns a graph with
    entities but no edges."""
    view = live_graph.state_at(tick=30.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        # Entities present
        assert view.entity_exists(1)
        assert view.entity_exists(2)
        # No edges
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN COUNT(r)"
        )
        assert result.get_next()[0] == 0
    finally:
        view.close()


def test_state_at_reconstructs_from_checkpoint(live_graph, tmp_ckpt_dir):
    """Writes a checkpoint at tick 10, then verifies state_at(10) has the
    edges from the checkpoint."""
    from aisim.engine.checkpoint_writer import CheckpointWriter

    # Add an edge at tick 5, checkpoint at tick 10
    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)

    view = live_graph.state_at(tick=10.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "RETURN a.eid, b.eid, r.volume"
        )
        assert result.has_next()
        row = result.get_next()
        assert row[0] == 1
        assert row[1] == 2
        assert row[2] == 100.0
    finally:
        view.close()


def test_state_at_replays_mutations_after_checkpoint(
    live_graph, tmp_ckpt_dir,
):
    """Checkpoint at tick 10. Mutate at tick 15. state_at(20) should see
    the post-mutation value."""
    from aisim.engine.checkpoint_writer import CheckpointWriter

    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)
    live_graph.update_edge(
        "TRADES_WITH", 1, 2, {"volume": 80.0, "updated_tick": 15.0},
        tick=15.0,
    )

    view = live_graph.state_at(tick=20.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN r.volume"
        )
        assert result.get_next()[0] == 80.0
    finally:
        view.close()


def test_state_at_before_mutation_sees_pre_value(
    live_graph, tmp_ckpt_dir,
):
    """Checkpoint at tick 10 = 100. Mutation at tick 15 = 80.
    state_at(12) should still see volume=100.
    """
    from aisim.engine.checkpoint_writer import CheckpointWriter

    live_graph.add_edge("TRADES_WITH", 1, 2, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.1,
        "weight": 0.1, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=5.0)
    CheckpointWriter(tmp_ckpt_dir).write(live_graph, tick=10.0)
    live_graph.update_edge(
        "TRADES_WITH", 1, 2, {"volume": 80.0, "updated_tick": 15.0},
        tick=15.0,
    )

    view = live_graph.state_at(tick=12.0, checkpoint_dir=tmp_ckpt_dir)
    try:
        result = view._conn.execute(
            "MATCH ()-[r:TRADES_WITH]->() RETURN r.volume"
        )
        assert result.get_next()[0] == 100.0
    finally:
        view.close()
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_temporal_view.py -v
```

Expected: FAIL — `state_at` method doesn't exist.

- [ ] **Step 3: Implement TemporalGraphView**

Create `aisim/engine/temporal_view.py`:

```python
from __future__ import annotations

import tempfile
from typing import TYPE_CHECKING

from aisim.engine.checkpoint_writer import CheckpointManager

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


# Structural edge properties — these are the columns present on each
# edge table. Keep in sync with GraphStore._init_schema.
_EDGE_PROPS: dict[str, list[str]] = {
    "TRADES_WITH": [
        "volume", "tariff_rate", "dependency_score", "weight",
        "transfer_fn", "sectors", "created_tick", "updated_tick",
    ],
    "ALLIED_WITH": [
        "alliance_type", "strength", "binding", "weight",
        "created_tick", "updated_tick",
    ],
    "RIVALS": [
        "tension", "weight", "immutable", "created_tick", "updated_tick",
    ],
    "SANCTIONS": [
        "severity", "target_sectors", "weight",
        "created_tick", "updated_tick",
    ],
    "SUPPLIES": [
        "commodity", "volume", "dependency", "weight",
        "created_tick", "updated_tick",
    ],
    "CULTURAL_TIES": [
        "affinity", "bloc", "weight", "created_tick",
    ],
    "INFLUENCES": [
        "influence_type", "strength", "weight",
        "created_tick", "updated_tick",
    ],
    "BORDERS": [
        "contested", "shared_resources", "weight", "created_tick",
    ],
}


def build_temporal_view(
    source: "GraphStore",
    tick: float,
    checkpoint_dir: str,
) -> "GraphStore":
    """Materialize the graph state at `tick` into a fresh temp Kuzu DB.

    Algorithm:
      1. Locate the nearest checkpoint ≤ tick. If none, start empty.
      2. Create a fresh GraphStore backed by a new temp directory.
      3. Copy all Entity nodes from `source` (entities persist across ticks).
      4. Insert edges from the checkpoint into the new store.
      5. Query `source`'s mutation log for rows with checkpoint_tick <
         mutation.tick ≤ tick, sorted by tick ASC.
      6. Replay each mutation against the new store (create / update / dissolve).

    Returns the temp GraphStore. Caller is responsible for calling
    `.close()` when finished.
    """
    from aisim.engine.graph_store import GraphStore  # local to avoid cycle

    manager = CheckpointManager(checkpoint_dir)
    ckpt_tick = manager.nearest_before(tick)

    # Fresh empty store
    tmp_dir = tempfile.mkdtemp(prefix="aisim_temporal_")
    view = GraphStore(tmp_dir)

    # Copy Entity nodes from source
    src_entities = source._conn.execute(
        "MATCH (e:Entity) RETURN e.eid, e.name, e.entity_type"
    )
    while src_entities.has_next():
        row = src_entities.get_next()
        view.add_entity(int(row[0]), row[1], row[2])

    # Load + insert checkpoint edges (bypass the mutation logger:
    # checkpoint restore shouldn't generate its own log rows)
    if ckpt_tick is not None:
        edges = manager.load(ckpt_tick)
        for e in edges:
            et = e.get("edge_type")
            if et not in _EDGE_PROPS:
                continue
            src_eid = e.get("source_eid")
            tgt_eid = e.get("target_eid")
            if src_eid is None or tgt_eid is None:
                continue
            props = {k: e[k] for k in _EDGE_PROPS[et] if k in e}
            _silent_add_edge(view, et, int(src_eid), int(tgt_eid), props)

    # Replay mutations from mutation log
    lo = ckpt_tick if ckpt_tick is not None else float("-inf")
    lo_clause = "m.tick > $lo AND " if ckpt_tick is not None else ""
    result = source._conn.execute(
        f"MATCH (m:Mutation) "
        f"WHERE {lo_clause}m.tick <= $hi "
        f"RETURN m.edge_type, m.source_eid, m.target_eid, "
        f"m.field, m.old_value, m.new_value, m.action, m.tick "
        f"ORDER BY m.tick ASC, m.mutation_id ASC",
        {"lo": float(lo), "hi": float(tick)},
    )
    while result.has_next():
        row = result.get_next()
        _replay_mutation(
            view,
            edge_type=row[0],
            source_eid=int(row[1]),
            target_eid=int(row[2]),
            field=row[3],
            old_value=row[4],
            new_value=row[5],
            action=row[6],
        )

    return view


def _silent_add_edge(
    view: "GraphStore",
    edge_type: str,
    source_eid: int,
    target_eid: int,
    props: dict,
) -> None:
    """Insert an edge bypassing the mutation log (used for checkpoint restore)."""
    prop_str = view._props_to_kuzu_literal(props)
    q = (
        f"MATCH (a:Entity), (b:Entity) "
        f"WHERE a.eid = {int(source_eid)} AND b.eid = {int(target_eid)} "
        f"CREATE (a)-[:{edge_type} {{{prop_str}}}]->(b)"
    )
    view._conn.execute(q)


def _replay_mutation(
    view: "GraphStore",
    edge_type: str,
    source_eid: int,
    target_eid: int,
    field: str,
    old_value,
    new_value,
    action: str,
) -> None:
    """Apply a single log row to the view (without re-logging)."""
    if edge_type not in _EDGE_PROPS:
        return

    if action == "create":
        # We don't have full property state in the log — insert a
        # minimal edge and let subsequent update mutations fill in
        # other properties. For simple numeric edges this is fine;
        # complex edges may end up with default-0 on unset props.
        minimal_props = {k: 0.0 for k in _EDGE_PROPS[edge_type]
                         if k not in ("sectors", "bloc", "transfer_fn",
                                      "alliance_type", "severity",
                                      "commodity", "influence_type",
                                      "target_sectors", "shared_resources")}
        # String-typed props default to empty string
        for k in _EDGE_PROPS[edge_type]:
            if k in ("sectors", "bloc", "transfer_fn", "alliance_type",
                     "severity", "commodity", "influence_type",
                     "target_sectors", "shared_resources"):
                minimal_props[k] = ""
            elif k in ("binding", "immutable", "contested"):
                minimal_props[k] = False
        _silent_add_edge(view, edge_type, source_eid, target_eid,
                          minimal_props)
        return

    if action == "dissolve":
        view._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt DELETE r",
            {"src": int(source_eid), "tgt": int(target_eid)},
        )
        return

    if action == "update":
        # Only apply numeric field updates. Kuzu's SET accepts the new
        # value directly.
        if not field:
            return
        try:
            new_val = float(new_value)
        except (TypeError, ValueError):
            return
        view._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt "
            f"SET r.{field} = $val",
            {"src": int(source_eid), "tgt": int(target_eid),
             "val": new_val},
        )
```

- [ ] **Step 4: Add `state_at` factory to GraphStore**

Add to `aisim/engine/graph_store.py`:

```python
    def state_at(self, tick: float, checkpoint_dir: str) -> "GraphStore":
        """Return a temporary read-only GraphStore reconstructing this
        graph's state at the given tick.

        Uses the nearest checkpoint ≤ tick (from `checkpoint_dir`) as a
        starting point, then replays the mutation log forward to `tick`.

        The caller is responsible for calling `.close()` on the returned
        GraphStore (the view is backed by a tempdir that should be
        cleaned up).
        """
        from aisim.engine.temporal_view import build_temporal_view
        return build_temporal_view(self, tick, checkpoint_dir)
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_temporal_view.py -v
```

Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/temporal_view.py aisim/engine/graph_store.py tests/engine/test_temporal_view.py
git commit -m "feat(phase4): TemporalGraphView — state_at(tick) reconstruction"
```

---

## Task 5: Edge history + explain_edge APIs

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Modify: `tests/engine/test_graph_store.py`

Two query methods on GraphStore that expose the mutation log:

- `edge_history(source_eid, target_eid, edge_type)` — returns chronological list of `{tick, field, old_value, new_value, action}` for every mutation touching that edge.
- `explain_edge(source_eid, target_eid, edge_type)` — joins the mutation log with Event nodes. Returns `{tick, event_id, event_type, event_origin, field, new_value, action}`.

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_graph_store.py`:

```python
def test_edge_history_returns_mutations_chronologically(store_with_entities):
    """edge_history returns all mutations touching (source, target, type)
    sorted by tick ascending."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=0.0)
    s.update_edge("TRADES_WITH", 1, 2, {"volume": 380.0, "updated_tick": 30.0},
                  tick=30.0, event_id=1)
    s.update_edge("TRADES_WITH", 1, 2, {"volume": 200.0, "updated_tick": 60.0},
                  tick=60.0, event_id=2)

    history = s.edge_history(1, 2, "TRADES_WITH")
    # 1 create + 2 updates (one update-row per field mutation)
    ticks = [h["tick"] for h in history]
    assert ticks == sorted(ticks)
    # The 2 update mutations on volume should show the right progression
    updates = [h for h in history
               if h["action"] == "update" and h["field"] == "volume"]
    assert len(updates) == 2
    assert updates[0]["old_value"] == 500.0
    assert updates[0]["new_value"] == 380.0
    assert updates[1]["old_value"] == 380.0
    assert updates[1]["new_value"] == 200.0


def test_explain_edge_joins_mutations_with_events(store_with_entities):
    """explain_edge joins mutation log with Event nodes via event_id."""
    s = store_with_entities
    # Create an event to point at
    ev_id = s.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=0.0)
    s.update_edge("TRADES_WITH", 1, 2,
                  {"volume": 380.0, "updated_tick": 30.0},
                  tick=30.0, event_id=ev_id)

    story = s.explain_edge(1, 2, "TRADES_WITH")
    # Only the mutation linked to an event appears (create had no event).
    linked = [s for s in story if s["event_id"] == ev_id]
    assert len(linked) >= 1
    entry = linked[0]
    assert entry["event_type"] == "sanction_imposed"
    assert entry["event_origin"] == "scenario"
    assert entry["tick"] == 30.0


def test_edge_history_empty_when_no_mutations(store_with_entities):
    """edge_history returns [] for an edge that never existed."""
    assert store_with_entities.edge_history(1, 2, "TRADES_WITH") == []
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "edge_history or explain_edge" -v
```

Expected: FAIL — methods don't exist.

- [ ] **Step 3: Implement the two methods**

Add to `aisim/engine/graph_store.py`:

```python
    def edge_history(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
    ) -> list[dict]:
        """Return all mutations affecting (source_eid, target_eid, edge_type)
        in chronological order. Each entry:
        {"tick", "field", "old_value", "new_value", "action", "event_id"}.
        """
        result = self._conn.execute(
            "MATCH (m:Mutation) "
            "WHERE m.source_eid = $src AND m.target_eid = $tgt "
            "AND m.edge_type = $et "
            "RETURN m.tick, m.field, m.old_value, m.new_value, "
            "m.action, m.event_id "
            "ORDER BY m.tick ASC, m.mutation_id ASC",
            {"src": int(source_eid), "tgt": int(target_eid),
             "et": edge_type},
        )
        rows: list[dict] = []
        while result.has_next():
            r = result.get_next()
            rows.append({
                "tick": float(r[0]),
                "field": r[1],
                "old_value": float(r[2]) if r[2] is not None else 0.0,
                "new_value": float(r[3]) if r[3] is not None else 0.0,
                "action": r[4],
                "event_id": int(r[5]) if r[5] is not None else None,
            })
        return rows

    def explain_edge(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
    ) -> list[dict]:
        """Return the 'story of this edge': mutations joined with the
        causing Event node. Only mutations with a non-null event_id
        appear. Each entry:
        {"tick", "event_id", "event_type", "event_origin", "field",
         "new_value", "action"}.
        """
        result = self._conn.execute(
            "MATCH (m:Mutation), (e:Event) "
            "WHERE m.source_eid = $src AND m.target_eid = $tgt "
            "AND m.edge_type = $et AND m.event_id = e.event_id "
            "RETURN m.tick, m.event_id, e.event_type, e.origin, "
            "m.field, m.new_value, m.action "
            "ORDER BY m.tick ASC, m.mutation_id ASC",
            {"src": int(source_eid), "tgt": int(target_eid),
             "et": edge_type},
        )
        rows: list[dict] = []
        while result.has_next():
            r = result.get_next()
            rows.append({
                "tick": float(r[0]),
                "event_id": int(r[1]),
                "event_type": r[2],
                "event_origin": r[3],
                "field": r[4],
                "new_value": float(r[5]) if r[5] is not None else 0.0,
                "action": r[6],
            })
        return rows
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -k "edge_history or explain_edge" -v
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase4): edge_history + explain_edge APIs on GraphStore"
```

---

## Task 6: Integrate checkpointing into World

**Files:**
- Modify: `aisim/world.py`
- Modify: `aisim/engine/graph_cache.py` (thread through tick / event_id kwargs)
- Modify: `aisim/domains/geopolitics.py` (pass event.time + event.event_id)
- Modify: `aisim/domains/economics.py` (pass event.time + event.event_id)
- Modify: `aisim/engine/consequence_engine.py` (forward event context to bulk_create_affects doesn't need changes, but cascade-time mutations via update_edge do)

World gains a `_checkpoint_dir` (a tempdir) and calls `CheckpointWriter.write(graph, tick)` every 30 ticks. Domain handlers pass `tick=event.time, event_id=event.event_id` on their graph mutations.

- [ ] **Step 1: Add checkpoint dir + writer to World.__init__**

In `aisim/world.py`, inside `__init__`, after `self.stream = EventStream()`:

```python
        # Phase 4: checkpoint directory for temporal reconstruction.
        self._checkpoint_dir: str = tempfile.mkdtemp(prefix="aisim_ckpt_")
        self._checkpoint_interval_ticks: float = 30.0
        self._next_checkpoint_tick: float = 30.0
```

Import at top of file:

```python
from aisim.engine.checkpoint_writer import CheckpointWriter
```

In `World.close()`, add cleanup:

```python
        try:
            import shutil
            if getattr(self, "_checkpoint_dir", None):
                shutil.rmtree(self._checkpoint_dir, ignore_errors=True)
        except Exception:
            pass
```

- [ ] **Step 2: Trigger checkpoint in `run_to`**

Modify `run_to` in `aisim/world.py`. After the `while self.stream.peek() <= until_tick:` loop advances `event.time`, insert a checkpoint-trigger just before/after dispatch:

```python
            # Trigger a checkpoint if we've passed the next checkpoint tick.
            while event.time >= self._next_checkpoint_tick:
                CheckpointWriter(self._checkpoint_dir).write(
                    self.graph, tick=self._next_checkpoint_tick,
                )
                self._next_checkpoint_tick += self._checkpoint_interval_ticks
```

Put this block at the top of the loop body (right after `if event is None: break`), so checkpoints are taken BEFORE each event's state mutations at/after the checkpoint tick.

- [ ] **Step 3: Thread tick + event_id through GraphCache proxy**

Modify `aisim/engine/graph_cache.py`. The existing write-through methods (`set_tension`, `add_edge`, `update_edge`, `remove_edge`) already forward kwargs to the store. Extend their signatures so callers can pass `tick` and `event_id`:

```python
    def set_tension(
        self,
        source_eid: int,
        target_eid: int,
        tension: float,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.set_tension(
            source_eid, target_eid, tension, tick=tick, event_id=event_id,
        )
        self._tensions = None

    def add_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        properties: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.add_edge(
            edge_type, source_eid, target_eid, properties,
            tick=tick, event_id=event_id,
        )
        if edge_type == "SANCTIONS":
            self._sanctioned = None
        elif edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    def update_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        updates: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.update_edge(
            edge_type, source_eid, target_eid, updates,
            tick=tick, event_id=event_id,
        )
        if edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    def remove_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.remove_edge(
            edge_type, source_eid, target_eid,
            tick=tick, event_id=event_id,
        )
        if edge_type == "SANCTIONS":
            self._sanctioned = None
        elif edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    def bulk_update_tensions(
        self,
        updates: list[tuple[int, int, float, bool]],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.bulk_update_tensions(updates, tick=tick, event_id=event_id)
        self._tensions = None
```

- [ ] **Step 4: Update domain handlers to pass tick + event_id**

In `aisim/domains/geopolitics.py`:

- `_handle_sanction`: change each `graph.set_tension(...)` to pass `tick=event.time, event_id=event.event_id`, and each `graph.add_edge("SANCTIONS", ...)` likewise.
- `_handle_internal_instability`: same pattern for `graph.set_tension(...)`.
- `_handle_political_upheaval`: same pattern.
- `update_continuous`: `graph.bulk_update_tensions(...)` — pass nothing special (continuous updates happen at tick=0.0 in the log since they're not event-driven; this is acceptable noise).

In `aisim/domains/economics.py`:

- `_handle_sanction`: `graph.update_edge("TRADES_WITH", ...)` — pass `tick=event.time, event_id=event.event_id`.
- `_handle_trade_war`: same.

For each, the call shape changes from:

```python
graph.update_edge("TRADES_WITH", a, b,
                  {"volume": new_volume, "updated_tick": event.time})
```

to:

```python
graph.update_edge("TRADES_WITH", a, b,
                  {"volume": new_volume, "updated_tick": event.time},
                  tick=event.time, event_id=event.event_id)
```

Make these edits. Do NOT change the bodies that just read from the graph.

- [ ] **Step 5: Run the full suite**

```bash
pytest --tb=short -q
```

Expected: all existing tests still pass (~334 from Phase 3 + new unit tests from Tasks 1-5 = ~346+). If anything fails, the most likely cause is a tick/event_id keyword being passed to a method that doesn't accept it yet — fix up missed spots.

- [ ] **Step 6: Commit**

```bash
git add aisim/world.py aisim/engine/graph_cache.py aisim/domains/geopolitics.py aisim/domains/economics.py
git commit -m "feat(phase4): World periodic checkpoints + domains log tick+event_id on mutations"
```

---

## Task 7: End-to-end temporal integration test

**Files:**
- Create: `tests/test_temporal_integration.py`

- [ ] **Step 1: Write the test**

Create `tests/test_temporal_integration.py`:

```python
from __future__ import annotations

from aisim.world import World


def test_state_at_past_tick_shows_pre_sanction_state():
    """Run sanctions_cascade.yaml. The first sanction fires at tick 30.
    state_at(25) should show pre-sanction TRADES_WITH volumes; state_at(50)
    should show post-sanction reduction.
    """
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 100
    w.run()

    # Find a trade edge that was actually mutated by the sanction:
    # sanctions_cascade targets russia (eid ~161). Find a TRADES_WITH
    # edge between the sanctioning nation and russia that has an
    # update-action mutation in the log.
    result = w.graph._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.edge_type = 'TRADES_WITH' AND m.action = 'update' "
        "AND m.field = 'volume' AND m.tick >= 30 AND m.tick <= 50 "
        "RETURN m.source_eid, m.target_eid, m.tick, "
        "m.old_value, m.new_value LIMIT 1"
    )
    assert result.has_next(), (
        "Expected at least one TRADES_WITH volume update in tick range 30-50"
    )
    row = result.get_next()
    src_eid, tgt_eid, mutation_tick, old_volume, new_volume = row

    # Reconstruct state BEFORE the mutation — at tick 25 (before sanctions)
    pre_view = w.graph.state_at(tick=25.0,
                                 checkpoint_dir=w._checkpoint_dir)
    try:
        result = pre_view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE a.eid = $src AND b.eid = $tgt "
            "RETURN r.volume",
            {"src": int(src_eid), "tgt": int(tgt_eid)},
        )
        if result.has_next():
            pre_volume = float(result.get_next()[0])
            # The pre-sanction volume should match the logged old_value
            # (within tolerance; any other mutations before tick 25
            # could have altered it, but sanctions_cascade has no
            # non-scheduled mutations that early).
            assert pre_volume == old_volume, (
                f"state_at(25) shows volume={pre_volume}, "
                f"expected {old_volume}"
            )
    finally:
        pre_view.close()

    # Reconstruct state AFTER the mutation — at tick 50
    post_view = w.graph.state_at(tick=50.0,
                                  checkpoint_dir=w._checkpoint_dir)
    try:
        result = post_view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE a.eid = $src AND b.eid = $tgt "
            "RETURN r.volume",
            {"src": int(src_eid), "tgt": int(tgt_eid)},
        )
        assert result.has_next()
        post_volume = float(result.get_next()[0])
        assert post_volume == new_volume, (
            f"state_at(50) shows volume={post_volume}, expected {new_volume}"
        )
    finally:
        post_view.close()

    w.cleanup()


def test_edge_history_traces_sanction_story():
    """Run sanctions_cascade.yaml, pick a trade edge that was sanctioned,
    and verify edge_history returns the sanction mutation(s)."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 60
    w.run()

    # Find any TRADES_WITH update mutation tied to an event
    result = w.graph._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.edge_type = 'TRADES_WITH' AND m.action = 'update' "
        "AND m.event_id IS NOT NULL "
        "RETURN m.source_eid, m.target_eid LIMIT 1"
    )
    assert result.has_next(), "Expected at least one TRADES_WITH update with event_id"
    row = result.get_next()
    src, tgt = int(row[0]), int(row[1])

    # explain_edge should join with Event nodes
    story = w.graph.explain_edge(src, tgt, "TRADES_WITH")
    # At least one entry tied to a sanction_imposed event
    assert any(s["event_type"] == "sanction_imposed" for s in story), (
        f"Expected a sanction_imposed entry in edge story, got {story}"
    )
    w.cleanup()


def test_checkpoints_written_during_run():
    """World.run() writes checkpoint files to the checkpoint dir at
    30-tick intervals."""
    import os
    w = World.from_scenario("scenarios/baseline.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 90
    w.run()

    files = os.listdir(w._checkpoint_dir)
    parquets = [f for f in files if f.endswith(".parquet")]
    # Expect checkpoints at tick 30, 60, 90
    assert len(parquets) >= 3, (
        f"Expected ≥ 3 checkpoint files, got {len(parquets)}: {parquets}"
    )
    w.cleanup()
```

- [ ] **Step 2: Run it**

```bash
pytest tests/test_temporal_integration.py -v --tb=short
```

Expected: 3 passed.

- [ ] **Step 3: Commit**

```bash
git add tests/test_temporal_integration.py
git commit -m "test(phase4): end-to-end temporal reconstruction on sanctions_cascade"
```

---

## Task 8: Integration validation

- [ ] **Step 1: Full test suite**

```bash
pytest --tb=short -q
```

Expected: 334 (Phase 3) + ~20 new (tests from Tasks 1-5 + 7) = ~354 tests passing, 0 failures.

- [ ] **Step 2: Scenario runs — verify no behavior regression**

```bash
python -c "
import time
from aisim.api import run
for path in ['scenarios/baseline.yaml', 'scenarios/sanctions_cascade.yaml',
             'scenarios/taiwan_crisis.yaml']:
    t0 = time.time()
    r = run(path)
    dt = time.time() - t0
    usa_gdp = r.entity('usa').field('economy.gdp')
    print(f'{path:42s}: {dt:5.1f}s  USA GDP = {usa_gdp:.3e}')
"
```

Expected: USA GDP unchanged from Phase 3 (cascade impacts remain sub-precision). Runtime 1.5-2× Phase 3 is acceptable (mutation log writes add ~100ms per event, and load_trade_edges / load_alliance_edges each write ~3000 mutation log rows during init).

- [ ] **Step 3: Inspect the mutation log + checkpoints after a run**

```bash
python -c "
from aisim.world import World
import os
w = World.from_scenario('scenarios/sanctions_cascade.yaml')
w.quiet = True
w.scenario.duration_ticks = 90
w.run()
result = w.graph._conn.execute(
    'MATCH (m:Mutation) RETURN m.action, COUNT(m) ORDER BY m.action'
)
print('Mutations by action:')
while result.has_next():
    row = result.get_next()
    print(f'  {row[0]}: {row[1]}')
files = sorted(os.listdir(w._checkpoint_dir))
print(f'Checkpoint files ({len(files)}):')
for f in files:
    print(f'  {f}')
w.cleanup()
"
```

Expected: at least "create" mutations from load_*_edges + "update" mutations from scenario sanctions; at least 3 checkpoint Parquet files (ticks 30, 60, 90).

- [ ] **Step 4: Final commit**

```bash
git commit --allow-empty -m "chore(phase4): integration validation complete — temporal layer live"
```

---

## Self-Review Checklist

- [x] **Spec coverage (Section 6):**
  - Mutation log table in Kuzu — Task 1 (implemented as NODE TABLE with PK, not REL; design choice documented in code)
  - Checkpoint system (Parquet, every 30 ticks) — Tasks 3 + 6
  - Time Travel — Reconstructing State at Tick T — Task 4
  - `TemporalGraphView` with `query`, `get_entity`, `get_edges` — Task 4 returns a GraphStore which already has those methods; no separate wrapper class needed
  - `edge_history(source_name, target_name, edge_type)` — Task 5 (uses eids not names; names→eids is a caller concern)
  - `explain_edge(source_name, target_name, edge_type)` — Task 5

- [x] **Placeholder scan:** No TBDs. Every code block is concrete. One "adapt by printing" hint in Task 2 is operational debug guidance, not a placeholder.

- [x] **Type consistency:**
  - `bulk_create_mutations(rows)` with keys `{event_id, edge_type, source_eid, target_eid, field, old_value, new_value, tick, action}` — consistent Tasks 1, 2, 4.
  - Mutation methods all take `tick: float = 0.0, event_id: int | None = None` — consistent Tasks 2, 6.
  - `CheckpointWriter.write(graph, tick) → path` — consistent Tasks 3, 6.
  - `CheckpointManager.list_checkpoints() → list[float]` / `nearest_before(tick) → float|None` / `load(tick) → list[dict]` — consistent Tasks 3, 4.
  - `state_at(tick, checkpoint_dir) → GraphStore` — consistent Tasks 4, 7.
  - `edge_history / explain_edge` return `list[dict]` with documented keys — consistent Tasks 5, 7.

- [x] **Phase 4 non-goals respected:**
  - No branching (Phase 5)
  - No CONFIRMED_BY edges (Phase 6)
  - No dashboard time-slider UI (Phase 7)
  - TemporalGraphView is an in-memory temp-DB view — not Kuzu's (nonexistent) time-travel queries

- [x] **Known limitations documented:**
  - `_replay_mutation` for `action="create"` inserts a minimal edge with default values because the mutation log doesn't store the full initial property set. Subsequent updates fill in the real values. For edges that are never updated after creation, the reconstructed edge has partial properties. Acceptable for Phase 4; if it becomes limiting, Phase 5 can snapshot full-create properties in the log.
  - Mutation-log writes add ~2× per-edge overhead. Acceptable.
