from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq

from aisim.engine import ecs_snapshot

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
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

    def write(
        self,
        graph: "GraphStore",
        tick: float,
        world_state: "WorldState | None" = None,
    ) -> str:
        """Serialize all structural edges in `graph` to a Parquet file.

        If `world_state` is provided, also writes a components Parquet
        named ``components_<tick>.parquet`` alongside the edge file.

        Returns the written edge file path.
        """
        path = self._write_edges(graph, tick)
        if world_state is not None:
            ecs_snapshot.write(
                world_state,
                self._components_path_for(tick),
                tick=tick,
            )
        return path

    def _write_edges(self, graph: "GraphStore", tick: float) -> str:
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

    def _components_path_for(self, tick: float) -> str:
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(
            self.checkpoint_dir, f"components_{tick_str}.parquet",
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
        """Return the largest checkpoint tick <= `tick`, or None if none."""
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

    def components_path_for(self, tick: float) -> str:
        """Return the expected path for the components Parquet at `tick`."""
        tick_str = f"{int(tick)}" if tick == int(tick) else f"{tick:.3f}"
        return os.path.join(
            self.checkpoint_dir, f"components_{tick_str}.parquet",
        )

    def has_components(self, tick: float) -> bool:
        """Return True if a components Parquet exists for `tick`."""
        return os.path.exists(self.components_path_for(tick))
