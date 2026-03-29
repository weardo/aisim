from __future__ import annotations

import os
from collections import deque

import pyarrow as pa
import pyarrow.parquet as pq

from aisim.engine.event_bus import StateChange

_SCHEMA = pa.schema([
    ("tick", pa.float64()),
    ("entity_id", pa.int64()),
    ("component", pa.string()),
    ("field", pa.string()),
    ("old_value", pa.string()),
    ("new_value", pa.string()),
    ("domain", pa.string()),
    ("trigger", pa.string()),
    ("caused_by", pa.string()),
])


class ProvenanceStore:
    """In-memory ring buffer + optional Parquet streaming for state change history."""

    def __init__(self, memory_depth: int = 100, parquet_dir: str | None = None, flush_threshold: int = 1000) -> None:
        self._memory: deque[StateChange] = deque(maxlen=memory_depth)
        self._buffer: list[StateChange] = []
        self._parquet_dir = parquet_dir
        self._flush_threshold = flush_threshold
        self._file_counter = 0
        if parquet_dir and not os.path.exists(parquet_dir):
            os.makedirs(parquet_dir)

    def record(self, change: StateChange) -> None:
        self._memory.append(change)
        if self._parquet_dir is not None:
            self._buffer.append(change)
            if len(self._buffer) >= self._flush_threshold:
                self.flush()

    def record_many(self, changes: list[StateChange]) -> None:
        for c in changes:
            self.record(c)

    def query_recent(self, entity_id: int | None = None, field: str | None = None, n: int = 10) -> list[StateChange]:
        results = list(self._memory)
        if entity_id is not None:
            results = [r for r in results if r.entity_id == entity_id]
        if field is not None:
            results = [r for r in results if r.field == field]
        return results[-n:]

    def flush(self) -> None:
        if not self._buffer or not self._parquet_dir:
            return
        table = pa.table({
            "tick": [c.tick for c in self._buffer],
            "entity_id": [c.entity_id for c in self._buffer],
            "component": [c.component for c in self._buffer],
            "field": [c.field for c in self._buffer],
            "old_value": [str(c.old_value) for c in self._buffer],
            "new_value": [str(c.new_value) for c in self._buffer],
            "domain": [c.domain for c in self._buffer],
            "trigger": [c.trigger for c in self._buffer],
            "caused_by": [",".join(c.caused_by) if c.caused_by else "" for c in self._buffer],
        }, schema=_SCHEMA)
        path = os.path.join(self._parquet_dir, f"provenance_{self._file_counter:04d}.parquet")
        pq.write_table(table, path)
        self._file_counter += 1
        self._buffer.clear()

    def close(self) -> None:
        self.flush()
