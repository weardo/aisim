from __future__ import annotations

import os
import tempfile

import kuzu


class GraphStore:
    """Kuzu-backed graph store for entity relationships.

    Replaces NetworkX DependencyGraph. All entity relationships live here
    as typed edges. Entity attributes remain in Esper ECS.

    Args:
        db_path: Path for the Kuzu database file. If an existing directory is
            provided, the database file is created as ``graph.db`` inside it.

    For throwaway stores (tests, scenario runs), use ``GraphStore.create_temp()``
    — it creates a self-cleaning ``TemporaryDirectory`` that survives even if
    ``.close()`` is never called (auto-removed on GC or interpreter exit).
    """

    def __init__(self, db_path: str) -> None:
        # Kuzu requires a file path, not a directory path.
        # When callers pass a directory (e.g. from tempfile.mkdtemp), create
        # the database file inside that directory.
        if os.path.isdir(db_path):
            db_path = os.path.join(db_path, "graph.db")
        self._db = kuzu.Database(db_path)
        self._conn = kuzu.Connection(self._db)
        # If the store was created via create_temp(), this holds a
        # TemporaryDirectory that will auto-clean on GC / exit.
        self._owned_tmpdir: tempfile.TemporaryDirectory | None = None
        self._init_schema()

    @classmethod
    def create_temp(cls, prefix: str = "aisim_graph_") -> "GraphStore":
        """Create a GraphStore backed by a self-managing temp directory.

        The temp dir is cleaned up automatically:
          - when ``.close()`` is called explicitly
          - when the GraphStore (and its owned TemporaryDirectory) is
            garbage-collected
          - when the Python interpreter exits normally

        This is the recommended constructor for tests and scenario runs —
        callers don't need to remember to call ``.close()``.
        """
        tmpdir = tempfile.TemporaryDirectory(prefix=prefix)
        store = cls(os.path.join(tmpdir.name, "graph.db"))
        store._owned_tmpdir = tmpdir
        return store

    def _init_schema(self) -> None:
        self._conn.execute(
            "CREATE NODE TABLE IF NOT EXISTS Entity("
            "eid INT64, name STRING, entity_type STRING, "
            "PRIMARY KEY (eid))"
        )
        self._conn.execute(
            "CREATE NODE TABLE IF NOT EXISTS Event("
            "event_id INT64, event_type STRING, tick DOUBLE, severity STRING, "
            "source_eid INT64, target_eid INT64, origin STRING, payload STRING, "
            "PRIMARY KEY (event_id))"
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
        # Phase 6: Prediction nodes + CONFIRMED_BY edges
        self._conn.execute("""
            CREATE NODE TABLE IF NOT EXISTS Prediction (
                prediction_id SERIAL,
                source_event_id INT64,
                target_eid INT64,
                component STRING,
                field STRING,
                impact DOUBLE,
                horizon_days INT32,
                confidence DOUBLE,
                path_signature STRING,
                created_tick DOUBLE,
                pending_until_tick DOUBLE,
                resolution STRING DEFAULT 'pending',
                PRIMARY KEY (prediction_id)
            )
        """)
        self._conn.execute("""
            CREATE REL TABLE IF NOT EXISTS CONFIRMED_BY (
                FROM Prediction TO Event,
                matched_tick DOUBLE,
                match_strength DOUBLE,
                match_horizon_used INT32
            )
        """)

    def list_tables(self) -> list[str]:
        result = self._conn.execute("CALL show_tables() RETURN name")
        tables = []
        while result.has_next():
            tables.append(result.get_next()[0])
        return tables

    def close(self) -> None:
        """Release Kuzu resources and, if this store owns a TemporaryDirectory
        (created via ``create_temp``), clean it up.

        Safe to call multiple times.
        """
        try:
            del self._conn
        except AttributeError:
            pass
        try:
            del self._db
        except AttributeError:
            pass
        tmp = getattr(self, "_owned_tmpdir", None)
        if tmp is not None:
            try:
                tmp.cleanup()
            except Exception:
                # TemporaryDirectory.cleanup raises if already cleaned
                # on Windows / certain Python versions. Idempotent-safe.
                pass
            self._owned_tmpdir = None

    # ------------------------------------------------------------------
    # Task 2: Entity Node CRUD
    # ------------------------------------------------------------------

    def add_entity(self, eid: int, name: str, entity_type: str) -> None:
        """Create an Entity node. Raises ValueError if eid already exists."""
        if self.entity_exists(eid):
            raise ValueError(f"Entity with eid={eid} already exists")
        self._conn.execute(
            "CREATE (:Entity {eid: $eid, name: $name, entity_type: $etype})",
            {"eid": eid, "name": name, "etype": entity_type},
        )

    def get_entity(self, eid: int) -> dict | None:
        """Return entity dict or None if not found."""
        result = self._conn.execute(
            "MATCH (e:Entity) WHERE e.eid = $eid "
            "RETURN e.eid, e.name, e.entity_type",
            {"eid": eid},
        )
        if result.has_next():
            row = result.get_next()
            return {"eid": row[0], "name": row[1], "entity_type": row[2]}
        return None

    def entity_exists(self, eid: int) -> bool:
        """Return True if an Entity node with the given eid exists."""
        result = self._conn.execute(
            "MATCH (e:Entity) WHERE e.eid = $eid RETURN COUNT(*)",
            {"eid": eid},
        )
        return result.get_next()[0] > 0

    def sync_entities(self, registry: object, entity_type: str = "nation") -> None:
        """Bulk-create Entity nodes from an EntityRegistry.

        Only creates nodes that do not already exist (idempotent). Uses a
        single bulk UNWIND query for all new entities — ~10x faster than
        iterating add_entity.
        """
        name_to_id: dict[str, int] = registry._name_to_id  # type: ignore[attr-defined]
        # Fetch all existing eids in one query
        result = self._conn.execute("MATCH (e:Entity) RETURN e.eid")
        existing: set[int] = set()
        while result.has_next():
            existing.add(result.get_next()[0])
        # Build batch of new entities only
        batch = [
            {"eid": eid, "name": name, "etype": entity_type}
            for name, eid in name_to_id.items()
            if eid not in existing
        ]
        if not batch:
            return
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Entity {eid: row.eid, name: row.name, entity_type: row.etype})",
            {"batch": batch},
        )

    # ------------------------------------------------------------------
    # Task 3: Structural Edge CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _props_to_kuzu_literal(props: dict) -> str:
        """Render a properties dict as a Kuzu inline property literal string."""
        parts: list[str] = []
        for k, v in props.items():
            if isinstance(v, bool):
                parts.append(f"{k}: {str(v).lower()}")
            elif isinstance(v, str):
                escaped = v.replace("'", "\\'")
                parts.append(f"{k}: '{escaped}'")
            else:
                parts.append(f"{k}: {v}")
        return ", ".join(parts)

    def add_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        properties: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Create a directed edge. Logs a create-mutation when tick is
        provided (or always, with tick=0 default)."""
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

    def bulk_add_edges(
        self,
        edge_type: str,
        rows: list[dict],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Batch-insert edges via UNWIND. Each row has src, tgt, and the
        edge's properties. Logs one create-mutation per row."""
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

    def get_edges_from(self, eid: int, edge_type: str) -> list[dict]:
        """Return all edges of edge_type going OUT from eid.

        Each dict contains 'target_eid' plus all edge properties.
        """
        q = (
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = {eid} "
            f"RETURN b.eid, r.*"
        )
        result = self._conn.execute(q)
        cols = result.get_column_names()
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            d: dict = {}
            for i, col in enumerate(cols):
                if col == "b.eid":
                    d["target_eid"] = row[i]
                else:
                    d[col.split(".", 1)[-1]] = row[i]
            rows.append(d)
        return rows

    def get_edges_to(self, eid: int, edge_type: str) -> list[dict]:
        """Return all edges of edge_type coming IN to eid.

        Each dict contains 'source_eid' plus all edge properties.
        """
        q = (
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE b.eid = {eid} "
            f"RETURN a.eid, r.*"
        )
        result = self._conn.execute(q)
        cols = result.get_column_names()
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            d: dict = {}
            for i, col in enumerate(cols):
                if col == "a.eid":
                    d["source_eid"] = row[i]
                else:
                    d[col.split(".", 1)[-1]] = row[i]
            rows.append(d)
        return rows

    def has_edge(self, edge_type: str, source_eid: int, target_eid: int) -> bool:
        """Return True if a directed edge of edge_type exists between source and target."""
        q = (
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = {source_eid} AND b.eid = {target_eid} "
            f"RETURN COUNT(*)"
        )
        result = self._conn.execute(q)
        return result.get_next()[0] > 0

    def update_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        updates: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Update edge properties. Preserves the immutable-RIVALS guard.

        Captures old values before the SET (in a separate query) and writes
        one update-mutation row per numeric field updated.
        """
        # Preserve existing immutable-RIVALS guard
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

        # Capture old values for each changed field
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

        # Apply the SET
        set_clauses = ", ".join(f"r.{k} = ${k}" for k in updates)
        self._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt SET {set_clauses}",
            {"src": int(source_eid), "tgt": int(target_eid), **updates},
        )

        # Log one mutation per numeric field changed
        for k, new_val in updates.items():
            if not isinstance(new_val, (int, float)):
                continue
            self._log_mutation(
                edge_type, source_eid, target_eid,
                field=k, old_value=old_values.get(k, 0.0),
                new_value=float(new_val),
                tick=tick, action="update", event_id=event_id,
            )

    def remove_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Delete an edge and log a dissolve-mutation."""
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

    # ------------------------------------------------------------------
    # Task 4: Drop-in get_affected and get_upstream
    # ------------------------------------------------------------------

    def get_affected(self, entity_id: int) -> list[dict]:
        """Return downstream trade dependencies for entity_id.

        Replicates the old DependencyGraph interface so TickProcessor works
        without changes. Queries TRADES_WITH edges going OUT from entity.
        """
        q = (
            f"MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            f"WHERE a.eid = {entity_id} "
            f"RETURN b.eid, r.weight, r.transfer_fn"
        )
        result = self._conn.execute(q)
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            rows.append({
                "downstream": row[0],
                "dep_type": "trade_dependency",
                "weight": row[1],
                "component_read": "Economy.trade_balance",
                "component_write": "Economy.gdp",
                "transfer_function": row[2] if row[2] is not None else "linear",
            })
        return rows

    def get_upstream(self, entity_id: int) -> list[dict]:
        """Return upstream trade dependencies for entity_id.

        Replicates the old DependencyGraph interface so TickProcessor works
        without changes. Queries TRADES_WITH edges coming IN to entity.
        """
        q = (
            f"MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            f"WHERE b.eid = {entity_id} "
            f"RETURN a.eid, r.weight, r.transfer_fn"
        )
        result = self._conn.execute(q)
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            rows.append({
                "upstream": row[0],
                "dep_type": "trade_dependency",
                "weight": row[1],
                "component_read": "Economy.trade_balance",
                "component_write": "Economy.gdp",
                "transfer_function": row[2] if row[2] is not None else "linear",
            })
        return rows

    # ------------------------------------------------------------------
    # Task 5: Sanctions and Tension Query Methods
    # ------------------------------------------------------------------

    def get_sanctions_received(self, eid: int) -> list[dict]:
        """Return SANCTIONS edges pointing TO entity.

        Each dict: {"source_eid", "severity", "target_sectors", "weight"}.
        """
        q = (
            f"MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            f"WHERE b.eid = {eid} "
            f"RETURN a.eid, r.severity, r.target_sectors, r.weight"
        )
        result = self._conn.execute(q)
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            rows.append({
                "source_eid": row[0],
                "severity": row[1],
                "target_sectors": row[2],
                "weight": row[3],
            })
        return rows

    def get_sanctions_imposed(self, eid: int) -> list[dict]:
        """Return SANCTIONS edges FROM entity.

        Each dict: {"target_eid", "severity", "target_sectors", "weight"}.
        """
        q = (
            f"MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            f"WHERE a.eid = {eid} "
            f"RETURN b.eid, r.severity, r.target_sectors, r.weight"
        )
        result = self._conn.execute(q)
        rows: list[dict] = []
        while result.has_next():
            row = result.get_next()
            rows.append({
                "target_eid": row[0],
                "severity": row[1],
                "target_sectors": row[2],
                "weight": row[3],
            })
        return rows

    def is_sanctioned(self, eid: int) -> bool:
        """Return True if any SANCTIONS edges point to this entity."""
        q = (
            f"MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            f"WHERE b.eid = {eid} "
            f"RETURN COUNT(*)"
        )
        result = self._conn.execute(q)
        return result.get_next()[0] > 0

    def get_tension(self, source_eid: int, target_eid: int) -> float:
        """Return RIVALS edge tension, or 0.0 if no edge exists."""
        q = (
            f"MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            f"WHERE a.eid = {source_eid} AND b.eid = {target_eid} "
            f"RETURN r.tension"
        )
        result = self._conn.execute(q)
        if result.has_next():
            return float(result.get_next()[0])
        return 0.0

    def get_all_tensions(self, eid: int) -> dict[int, float]:
        """Return all RIVALS edges from entity as {target_eid: tension}."""
        q = (
            f"MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            f"WHERE a.eid = {eid} "
            f"RETURN b.eid, r.tension"
        )
        result = self._conn.execute(q)
        tensions: dict[int, float] = {}
        while result.has_next():
            row = result.get_next()
            tensions[row[0]] = float(row[1])
        return tensions

    def get_rivals(self, eid: int) -> list[int]:
        """Return list of target eids from all RIVALS edges originating at eid."""
        q = (
            f"MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            f"WHERE a.eid = {eid} "
            f"RETURN b.eid"
        )
        result = self._conn.execute(q)
        rivals: list[int] = []
        while result.has_next():
            rivals.append(result.get_next()[0])
        return rivals

    def set_tension(
        self,
        source_eid: int,
        target_eid: int,
        tension: float,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Set RIVALS tension. Creates the edge if missing, else updates
        the tension+weight fields. Logs the resulting mutation."""
        if self.has_edge("RIVALS", source_eid, target_eid):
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

    def bulk_update_tensions(
        self,
        updates: list[tuple[int, int, float, bool]],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Batch-update RIVALS tensions. Logs one update-mutation per
        (source, target) pair with old/new tension values."""
        if not updates:
            return

        # Snapshot existing non-immutable RIVALS tensions once for log rows
        old_map: dict[tuple[int, int], float] = {}
        pre = self._conn.execute(
            "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
            "WHERE r.immutable = false "
            "RETURN a.eid, b.eid, r.tension"
        )
        while pre.has_next():
            row = pre.get_next()
            old_map[(int(row[0]), int(row[1]))] = float(row[2])

        # Apply the batch update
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

        # Log one update-mutation per affected pair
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

    def get_all_sanctioned_entities(self) -> list[int]:
        """Return DISTINCT target eids from all SANCTIONS edges."""
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            "RETURN DISTINCT b.eid"
        )
        eids: list[int] = []
        while result.has_next():
            eids.append(result.get_next()[0])
        return eids

    # ------------------------------------------------------------------
    # Bulk read methods — avoid N+1 queries in simulation loops
    # ------------------------------------------------------------------

    def get_all_upstream_map(self) -> dict[int, list[dict]]:
        """Return all TRADES_WITH upstream edges grouped by downstream entity.

        Single query replaces N calls to get_upstream(). Use at the start of
        a continuous update phase to avoid N+1 queries.

        Returns {downstream_eid: [upstream_edge_dict, ...], ...} where each
        upstream_edge_dict has the same shape as get_upstream() items.
        """
        q = (
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "RETURN a.eid, b.eid, r.weight, r.transfer_fn"
        )
        result = self._conn.execute(q)
        grouped: dict[int, list[dict]] = {}
        while result.has_next():
            row = result.get_next()
            upstream_eid, downstream_eid, weight, tfn = row[0], row[1], row[2], row[3]
            grouped.setdefault(downstream_eid, []).append({
                "upstream": upstream_eid,
                "dep_type": "trade_dependency",
                "weight": weight,
                "component_read": "Economy.trade_balance",
                "component_write": "Economy.gdp",
                "transfer_function": tfn if tfn is not None else "linear",
            })
        return grouped

    def get_sanctioned_eids(self) -> set[int]:
        """Return set of entity IDs that have at least one SANCTIONS edge pointing to them.

        Single query replaces N calls to is_sanctioned().
        """
        result = self._conn.execute(
            "MATCH (a:Entity)-[r:SANCTIONS]->(b:Entity) "
            "RETURN DISTINCT b.eid"
        )
        eids: set[int] = set()
        while result.has_next():
            eids.add(result.get_next()[0])
        return eids

    def get_all_tensions_map(self, include_immutable: bool = False) -> dict[int, dict[int, float]]:
        """Return all RIVALS edges grouped by source.

        Single query replaces N calls to get_all_tensions(). When
        include_immutable is False (default), immutable grievance edges are
        excluded — use that variant when iterating for tension decay.

        Returns {source_eid: {target_eid: tension, ...}, ...}.
        """
        if include_immutable:
            q = "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) RETURN a.eid, b.eid, r.tension"
        else:
            q = (
                "MATCH (a:Entity)-[r:RIVALS]->(b:Entity) "
                "WHERE r.immutable = false "
                "RETURN a.eid, b.eid, r.tension"
            )
        result = self._conn.execute(q)
        grouped: dict[int, dict[int, float]] = {}
        while result.has_next():
            row = result.get_next()
            grouped.setdefault(row[0], {})[row[1]] = float(row[2])
        return grouped

    # ------------------------------------------------------------------
    # Phase 2 Task 1: Event node CRUD
    # ------------------------------------------------------------------

    def _next_event_id(self) -> int:
        """Return the next unused event_id. Called internally by create_event /
        bulk_create_events. Cached after the first call.
        """
        if not hasattr(self, "_event_id_counter"):
            result = self._conn.execute(
                "MATCH (e:Event) RETURN COALESCE(MAX(e.event_id), 0)"
            )
            max_id = result.get_next()[0]
            self._event_id_counter = int(max_id)
        self._event_id_counter += 1
        return self._event_id_counter

    def create_event(
        self,
        event_type: str,
        tick: float,
        severity: str,
        source_eid: int,
        target_eid: int | None,
        origin: str,
        payload: str,
    ) -> int:
        """Create a single Event node. Returns the assigned event_id."""
        eid = self._next_event_id()
        tgt_literal = "NULL" if target_eid is None else str(int(target_eid))
        payload_escaped = payload.replace("'", "\\'")
        self._conn.execute(
            f"CREATE (:Event {{event_id: {eid}, event_type: '{event_type}', "
            f"tick: {float(tick)}, severity: '{severity}', "
            f"source_eid: {int(source_eid)}, target_eid: {tgt_literal}, "
            f"origin: '{origin}', payload: '{payload_escaped}'}})"
        )
        return eid

    def bulk_create_events(self, rows: list[dict]) -> list[int]:
        """Batch-create Event nodes via UNWIND.

        Each row must have keys: event_type, tick, severity, source_eid,
        target_eid (may be None), origin, payload.
        Returns the list of assigned event_ids in the same order as rows.
        """
        if not rows:
            return []
        ids: list[int] = []
        batch: list[dict] = []
        for row in rows:
            new_id = self._next_event_id()
            ids.append(new_id)
            batch.append({
                "event_id": new_id,
                "event_type": row["event_type"],
                "tick": float(row["tick"]),
                "severity": row.get("severity", ""),
                "source_eid": int(row["source_eid"]),
                "target_eid": (
                    int(row["target_eid"])
                    if row.get("target_eid") is not None else None
                ),
                "origin": row["origin"],
                "payload": row.get("payload", ""),
            })
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Event {event_id: row.event_id, event_type: row.event_type, "
            "tick: row.tick, severity: row.severity, "
            "source_eid: row.source_eid, "
            "target_eid: CAST(row.target_eid, 'INT64'), "
            "origin: row.origin, payload: row.payload})",
            {"batch": batch},
        )
        return ids

    def get_event(self, event_id: int) -> dict | None:
        """Return Event node as dict or None if missing."""
        result = self._conn.execute(
            "MATCH (e:Event) WHERE e.event_id = $eid "
            "RETURN e.event_type, e.tick, e.severity, e.source_eid, "
            "e.target_eid, e.origin, e.payload",
            {"eid": int(event_id)},
        )
        if result.has_next():
            row = result.get_next()
            return {
                "event_id": int(event_id),
                "event_type": row[0],
                "tick": float(row[1]),
                "severity": row[2],
                "source_eid": int(row[3]) if row[3] is not None else None,
                "target_eid": int(row[4]) if row[4] is not None else None,
                "origin": row[5],
                "payload": row[6],
            }
        return None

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
        """Batch-insert MUTATES edges from Event to Entity."""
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
        """Batch-insert TRIGGERS edges Event -> Event."""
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

    # ------------------------------------------------------------------
    # Mutation log (Phase 4)
    # ------------------------------------------------------------------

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
        """Append one mutation log row. Thin wrapper around
        bulk_create_mutations to keep call sites terse."""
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

    # ------------------------------------------------------------------
    # Phase 4: Edge history query APIs
    # ------------------------------------------------------------------

    def edge_history(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
    ) -> list[dict]:
        """Return all mutations affecting (source_eid, target_eid, edge_type)
        in chronological order.

        Each entry is a dict with keys:
            tick, field, old_value, new_value, action, event_id

        event_id is None for bootstrap mutations (CSV loading, etc.)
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
        appear (bootstrap mutations without an event are excluded).

        Each entry is a dict with keys:
            tick, event_id, event_type, event_origin, field, new_value, action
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

    # ------------------------------------------------------------------
    # Phase 4 Task 4: TemporalGraphView factory
    # ------------------------------------------------------------------

    def state_at(self, tick: float, checkpoint_dir: str) -> "GraphStore":
        """Return a fresh, self-cleaning GraphStore that reconstructs the
        state of this graph at the given past tick.

        Uses the nearest checkpoint <= tick (from `checkpoint_dir`) as a
        starting point, then replays this graph's mutation log forward
        from (checkpoint_tick, tick].

        The returned GraphStore owns its own TemporaryDirectory, so cleanup
        happens automatically on GC / process exit. Callers can also call
        `.close()` explicitly for determinism.
        """
        from aisim.engine.temporal_view import build_temporal_view
        return build_temporal_view(self, tick, checkpoint_dir)

    # ------------------------------------------------------------------
    # Phase 3 Task 2: cascade_query
    # ------------------------------------------------------------------

    def cascade_query(
        self,
        origin_eid: int,
        max_depth: int,
        min_weight: float,
        edge_type_filter: list[str] | None = None,
    ) -> list[dict]:
        """Variable-length Cypher traversal from origin_eid outward.

        Returns one result per (affected_eid, path) pair with keys:
          - affected_eid: int            the entity at the end of the path
          - rel_types: list[str]         edge labels along the path
          - weights: list[float]         edge weights along the path
          - node_chain: list[int]        entity IDs along the path (including origin)
          - depth: int                   path length (== len(rel_types))

        Kuzu requires max_depth to be a literal integer in the query text.

        edge_type_filter: if provided, only traverse these edge types.
            e.g. ["TRADES_WITH", "SUPPLIES"]. Reduces combinatorial
            explosion on dense structural subgraphs (e.g. ALLIED_WITH).
            None = traverse all edge types (default; use sparingly on
            real-scale graphs). An empty list returns no paths
            (interpreted as "no edge types wanted").
        """
        if max_depth <= 0:
            return []
        max_depth = int(max_depth)
        if max_depth > 10:
            max_depth = 10

        # Kuzu relationship-label filter in variable-length pattern:
        # -[rels:TYPE1|TYPE2* 1..N (r, n | WHERE r.weight > $mw)]->
        if edge_type_filter is not None:
            # Validate: only allow known edge types to prevent injection
            # (although the input is from PathClassifier's table, so it
            # should be safe — defense in depth).
            safe_types = [t for t in edge_type_filter if t.replace("_", "").isalnum()]
            if not safe_types:
                return []
            label_clause = ":" + "|".join(safe_types)
        else:
            label_clause = ""

        q = (
            f"MATCH path = (origin:Entity)"
            f"-[rels{label_clause}* 1..{max_depth} "
            f"(r, n | WHERE r.weight > $mw)]->"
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
        if isinstance(rel, dict):
            return rel.get("_label") or rel.get("label") or ""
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

    # ------------------------------------------------------------------
    # Task 6: Sync Verification
    # ------------------------------------------------------------------

    def verify_sync(self, world: object, registry: object) -> None:
        """Assert all registry entities have corresponding Kuzu nodes.

        Raises AssertionError with message
        "Entity 'name' (eid=N) missing from Kuzu" for the first mismatch.
        """
        name_to_id: dict[str, int] = registry._name_to_id  # type: ignore[attr-defined]
        for name, eid in name_to_id.items():
            if not self.entity_exists(eid):
                raise AssertionError(
                    f"Entity '{name}' (eid={eid}) missing from Kuzu"
                )

    # ------------------------------------------------------------------
    # Phase 6 Task 6: Prediction node + CONFIRMED_BY edge helpers
    # ------------------------------------------------------------------

    def bulk_create_predictions(self, rows: list[dict]) -> None:
        """Batch-insert Prediction nodes via UNWIND.

        Each row must have keys: source_event_id, target_eid, component,
        field, impact, horizon_days, confidence, path_signature,
        created_tick, pending_until_tick.
        prediction_id is auto-assigned by SERIAL PK.
        """
        if not rows:
            return
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Prediction {"
            "  source_event_id: row.source_event_id, "
            "  target_eid: row.target_eid, "
            "  component: row.component, "
            "  field: row.field, "
            "  impact: row.impact, "
            "  horizon_days: CAST(row.horizon_days, 'INT32'), "
            "  confidence: row.confidence, "
            "  path_signature: row.path_signature, "
            "  created_tick: row.created_tick, "
            "  pending_until_tick: row.pending_until_tick, "
            "  resolution: 'pending'"
            "})",
            {"batch": rows},
        )

    def bulk_create_confirmed_by(self, rows: list[dict]) -> None:
        """Batch-insert CONFIRMED_BY edges from Prediction to Event.

        Each row must have keys: prediction_id, observation_event_id,
        matched_tick, match_strength, match_horizon_used.
        Also updates the matched predictions' resolution to 'confirmed'.
        """
        if not rows:
            return
        self._conn.execute(
            "UNWIND $batch AS row "
            "MATCH (p:Prediction), (e:Event) "
            "WHERE p.prediction_id = row.prediction_id "
            "AND e.event_id = row.observation_event_id "
            "CREATE (p)-[:CONFIRMED_BY {"
            "  matched_tick: row.matched_tick, "
            "  match_strength: row.match_strength, "
            "  match_horizon_used: CAST(row.match_horizon_used, 'INT32')"
            "}]->(e)",
            {"batch": rows},
        )
        # Update prediction resolution to confirmed
        self._conn.execute(
            "UNWIND $ids AS pid "
            "MATCH (p:Prediction) WHERE p.prediction_id = pid "
            "SET p.resolution = 'confirmed'",
            {"ids": [r["prediction_id"] for r in rows]},
        )

    def pending_predictions(self, current_tick: float) -> list[dict]:
        """Return all Prediction nodes with resolution='pending' and
        pending_until_tick > current_tick.

        Returns a list of dicts with all prediction fields.
        """
        result = self._conn.execute(
            "MATCH (p:Prediction) "
            "WHERE p.resolution = 'pending' AND p.pending_until_tick > $t "
            "RETURN p.prediction_id, p.source_event_id, p.target_eid, "
            "p.component, p.field, p.impact, p.horizon_days, p.confidence, "
            "p.path_signature, p.created_tick, p.pending_until_tick",
            {"t": float(current_tick)},
        )
        out: list[dict] = []
        while result.has_next():
            row = result.get_next()
            out.append({
                "prediction_id": int(row[0]),
                "source_event_id": int(row[1]),
                "target_eid": int(row[2]),
                "component": row[3],
                "field": row[4],
                "impact": float(row[5]),
                "horizon_days": int(row[6]),
                "confidence": float(row[7]),
                "path_signature": row[8],
                "created_tick": float(row[9]),
                "pending_until_tick": float(row[10]),
            })
        return out

    def mark_predictions_missed(self, current_tick: float) -> int:
        """Set resolution='missed' on all Prediction nodes that are still
        'pending' but whose pending_until_tick has passed.

        Returns total count of 'missed' predictions after the update.
        """
        self._conn.execute(
            "MATCH (p:Prediction) "
            "WHERE p.resolution = 'pending' AND p.pending_until_tick <= $t "
            "SET p.resolution = 'missed'",
            {"t": float(current_tick)},
        )
        result = self._conn.execute(
            "MATCH (p:Prediction) WHERE p.resolution = 'missed' RETURN COUNT(p)"
        )
        return int(result.get_next()[0])

    # ------------------------------------------------------------------
    # Phase 7: Relationship-mutation API (strength-based spectra)
    # ------------------------------------------------------------------

    # Map each relationship type to the property that carries its "strength"
    # signal (as read by the temporal router and mutation handlers).
    _STRENGTH_FIELD: dict[str, str] = {
        "TRADES_WITH": "weight",
        "ALLIED_WITH": "strength",
        "RIVALS": "tension",
        "SANCTIONS": "weight",
        "SUPPLIES": "weight",
        "CULTURAL_TIES": "affinity",
        "INFLUENCES": "strength",
        "BORDERS": "weight",
    }

    # Minimal default properties for each relationship type, used when
    # upsert_relationship creates a new edge from scratch.
    _EDGE_DEFAULTS: dict[str, dict] = {
        "TRADES_WITH": {
            "volume": 0.0, "tariff_rate": 0.0, "dependency_score": 0.0,
            "weight": 0.0, "transfer_fn": "linear", "sectors": "",
        },
        "ALLIED_WITH": {
            "alliance_type": "", "strength": 0.0, "binding": False,
            "weight": 0.0,
        },
        "RIVALS": {
            "tension": 0.0, "weight": 0.0, "immutable": False,
        },
        "SANCTIONS": {
            "severity": "", "target_sectors": "", "weight": 0.0,
        },
        "SUPPLIES": {
            "commodity": "", "volume": 0.0, "dependency": 0.0, "weight": 0.0,
        },
        "CULTURAL_TIES": {
            "affinity": 0.0, "bloc": "", "weight": 0.0,
        },
        "INFLUENCES": {
            "influence_type": "", "strength": 0.0, "weight": 0.0,
        },
        "BORDERS": {
            "contested": False, "shared_resources": "", "weight": 0.0,
        },
    }

    def _get_current_strength(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
    ) -> float | None:
        """Return the current strength value of an edge, or None if no edge exists."""
        field = self._STRENGTH_FIELD.get(edge_type, "weight")
        q = (
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt "
            f"RETURN r.{field}"
        )
        result = self._conn.execute(q, {"src": int(source_eid), "tgt": int(target_eid)})
        if result.has_next():
            val = result.get_next()[0]
            return float(val) if val is not None else 0.0
        return None

    def upsert_relationship(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
        strength_delta: float,
        tick: float,
        floor: float = 0.0,
        ceiling: float = 1.0,
    ) -> float:
        """Add `strength_delta` to the current strength of an edge, clamped to
        [floor, ceiling]. Creates the edge with default properties if it does
        not exist. Returns the new strength value.

        The strength field used depends on the edge type (weight, strength,
        tension, or affinity — see _STRENGTH_FIELD). Both that field and the
        generic ``weight`` column are updated together so the cascade_query
        weight-filter always reflects the current strength.

        A Mutation log row is written so the temporal view correctly
        reconstructs strength history.
        """
        field = self._STRENGTH_FIELD.get(edge_type, "weight")
        current = self._get_current_strength(source_eid, target_eid, edge_type)

        if current is None:
            # Edge doesn't exist — create it with defaults then apply delta
            defaults = dict(self._EDGE_DEFAULTS.get(edge_type, {}))
            new_strength = max(floor, min(ceiling, 0.0 + strength_delta))
            defaults[field] = new_strength
            defaults["weight"] = new_strength
            defaults["created_tick"] = float(tick)
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                defaults["updated_tick"] = float(tick)
            self.add_edge(edge_type, source_eid, target_eid, defaults, tick=tick)
            # add_edge logs a "create" row with new_value=0.0.  The temporal
            # view's replay for "create" inserts a minimal all-zero edge and
            # then relies on "update" rows to restore real field values.
            # We must always emit "update" rows for the strength field (and
            # "weight" when it differs from the strength field) so that
            # state_at() correctly reflects the initial non-zero strength.
            if new_strength != 0.0:
                self._log_mutation(
                    edge_type, source_eid, target_eid,
                    field="weight", old_value=0.0, new_value=new_strength,
                    tick=tick, action="update", event_id=None,
                )
                if field != "weight":
                    self._log_mutation(
                        edge_type, source_eid, target_eid,
                        field=field, old_value=0.0, new_value=new_strength,
                        tick=tick, action="update", event_id=None,
                    )
            return new_strength
        else:
            old_strength = current
            new_strength = max(floor, min(ceiling, old_strength + strength_delta))
            updates: dict[str, object] = {field: new_strength, "weight": new_strength}
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                updates["updated_tick"] = float(tick)
            self.update_edge(edge_type, source_eid, target_eid, updates, tick=tick)
            return new_strength

    def attenuate_relationship(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
        factor: float,
        tick: float,
    ) -> float:
        """Multiply the current strength of an edge by `factor` (0.0 = fully
        suppress, 1.0 = no change). Creates the edge with strength 0.0 if it
        does not already exist. Returns the new strength value.
        """
        field = self._STRENGTH_FIELD.get(edge_type, "weight")
        current = self._get_current_strength(source_eid, target_eid, edge_type)

        if current is None:
            # Nothing to attenuate — create the edge at strength 0 so future
            # upserts have something to work with.
            defaults = dict(self._EDGE_DEFAULTS.get(edge_type, {}))
            defaults[field] = 0.0
            defaults["weight"] = 0.0
            defaults["created_tick"] = float(tick)
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                defaults["updated_tick"] = float(tick)
            self.add_edge(edge_type, source_eid, target_eid, defaults, tick=tick)
            return 0.0
        else:
            old_strength = current
            new_strength = max(0.0, min(1.0, old_strength * factor))
            updates: dict[str, object] = {field: new_strength, "weight": new_strength}
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                updates["updated_tick"] = float(tick)
            self.update_edge(edge_type, source_eid, target_eid, updates, tick=tick)
            return new_strength

    def set_relationship_strength(
        self,
        source_eid: int,
        target_eid: int,
        edge_type: str,
        to_strength: float,
        tick: float,
    ) -> float:
        """Set the strength of an edge to exactly `to_strength`, clamped to
        [0.0, 1.0]. Creates the edge with default properties if it does not
        exist. Returns the (clamped) value.
        """
        field = self._STRENGTH_FIELD.get(edge_type, "weight")
        new_strength = max(0.0, min(1.0, to_strength))
        current = self._get_current_strength(source_eid, target_eid, edge_type)

        if current is None:
            defaults = dict(self._EDGE_DEFAULTS.get(edge_type, {}))
            defaults[field] = new_strength
            defaults["weight"] = new_strength
            defaults["created_tick"] = float(tick)
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                defaults["updated_tick"] = float(tick)
            self.add_edge(edge_type, source_eid, target_eid, defaults, tick=tick)
            # Same as upsert_relationship: "create" log stores new_value=0.0 so
            # we need explicit "update" rows for temporal replay to see the real value.
            if new_strength != 0.0:
                self._log_mutation(
                    edge_type, source_eid, target_eid,
                    field="weight", old_value=0.0, new_value=new_strength,
                    tick=tick, action="update", event_id=None,
                )
                if field != "weight":
                    self._log_mutation(
                        edge_type, source_eid, target_eid,
                        field=field, old_value=0.0, new_value=new_strength,
                        tick=tick, action="update", event_id=None,
                    )
        else:
            updates: dict[str, object] = {field: new_strength, "weight": new_strength}
            if "updated_tick" in self._EDGE_DEFAULTS.get(edge_type, {}):
                updates["updated_tick"] = float(tick)
            self.update_edge(edge_type, source_eid, target_eid, updates, tick=tick)
        return new_strength
