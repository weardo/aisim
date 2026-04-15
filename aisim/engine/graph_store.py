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
