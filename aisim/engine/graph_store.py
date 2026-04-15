from __future__ import annotations

import os

import kuzu


class GraphStore:
    """Kuzu-backed graph store for entity relationships.

    Replaces NetworkX DependencyGraph. All entity relationships live here
    as typed edges. Entity attributes remain in Esper ECS.

    Args:
        db_path: Path for the Kuzu database file. If an existing directory is
            provided, the database file is created as ``graph.db`` inside it.
    """

    def __init__(self, db_path: str) -> None:
        # Kuzu requires a file path, not a directory path.
        # When callers pass a directory (e.g. from tempfile.mkdtemp), create
        # the database file inside that directory.
        if os.path.isdir(db_path):
            db_path = os.path.join(db_path, "graph.db")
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

        Only creates nodes that do not already exist (idempotent).
        """
        name_to_id: dict[str, int] = registry._name_to_id  # type: ignore[attr-defined]
        for name, eid in name_to_id.items():
            if not self.entity_exists(eid):
                self.add_entity(eid, name, entity_type)
