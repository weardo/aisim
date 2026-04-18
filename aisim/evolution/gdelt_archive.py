from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

import pyarrow as pa
import pyarrow.parquet as pq


class _EntityRegistryProtocol(Protocol):
    def eid_of(self, name: str) -> int | None: ...


@dataclass
class ArchivedEvent:
    """One row of the Parquet archive, materialized as a Python object."""
    event_id: str
    date: date
    cameo_code: str
    aisim_event_type: str
    source_country: str
    target_country: str | None
    source_eid: int | None
    target_eid: int | None
    goldstein: float
    num_mentions: int
    avg_tone: float
    source_url: str


class GDELTArchive:
    """Parquet-backed archive partitioned by date.

    Each date has at most one file: ``<root>/<YYYY-MM-DD>.parquet``.
    An index.json at the root tracks metadata (earliest/latest date,
    events_count per day) for fast list_dates().
    """

    _SCHEMA = pa.schema([
        pa.field("event_id", pa.string()),
        pa.field("date", pa.date32()),
        pa.field("cameo_code", pa.string()),
        pa.field("aisim_event_type", pa.string()),
        pa.field("source_country", pa.string()),
        pa.field("target_country", pa.string()),
        pa.field("source_eid", pa.int64()),
        pa.field("target_eid", pa.int64()),
        pa.field("goldstein", pa.float64()),
        pa.field("num_mentions", pa.int64()),
        pa.field("avg_tone", pa.float64()),
        pa.field("source_url", pa.string()),
    ])

    def __init__(self, root_dir: str) -> None:
        self.root_dir = str(root_dir)
        os.makedirs(self.root_dir, exist_ok=True)
        self._index_path = os.path.join(self.root_dir, "index.json")

    def write(self, events: list[dict], event_date: date) -> str:
        """Append events for the given date. Returns the written path.
        If a file for that date exists, it is overwritten (idempotent)."""
        path = self._path_for(event_date)
        rows = {
            col.name: [_coerce(col.name, e.get(col.name)) for e in events]
            for col in self._SCHEMA
        }
        table = pa.table(rows, schema=self._SCHEMA)
        pq.write_table(table, path)
        self._update_index(event_date, len(events))
        return path

    def read(self, start: date, end: date) -> Iterator[ArchivedEvent]:
        for d in self.list_dates():
            if d < start or d > end:
                continue
            path = self._path_for(d)
            if not os.path.exists(path):
                continue
            table = pq.read_table(path)
            for row in table.to_pylist():
                yield ArchivedEvent(
                    event_id=row["event_id"],
                    date=row["date"],
                    cameo_code=row["cameo_code"],
                    aisim_event_type=row["aisim_event_type"],
                    source_country=row["source_country"],
                    target_country=row["target_country"],
                    source_eid=row["source_eid"],
                    target_eid=row["target_eid"],
                    goldstein=row["goldstein"],
                    num_mentions=row["num_mentions"],
                    avg_tone=row["avg_tone"],
                    source_url=row["source_url"],
                )

    def list_dates(self) -> list[date]:
        if not os.path.isfile(self._index_path):
            return self._scan_dates_from_disk()
        with open(self._index_path) as f:
            data = json.load(f)
        return sorted(
            date.fromisoformat(d) for d in data.get("dates", {}).keys()
        )

    def _scan_dates_from_disk(self) -> list[date]:
        out: list[date] = []
        for name in os.listdir(self.root_dir):
            if name.endswith(".parquet"):
                try:
                    out.append(date.fromisoformat(name[: -len(".parquet")]))
                except ValueError:
                    continue
        return sorted(out)

    def _update_index(self, event_date: date, count: int) -> None:
        data: dict = {"dates": {}}
        if os.path.isfile(self._index_path):
            with open(self._index_path) as f:
                data = json.load(f)
        data.setdefault("dates", {})[event_date.isoformat()] = {"count": count}
        data["updated"] = datetime.now(timezone.utc).isoformat()
        tmp = self._index_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self._index_path)

    def _path_for(self, event_date: date) -> str:
        return os.path.join(self.root_dir, f"{event_date.isoformat()}.parquet")


def _coerce(column: str, value: object) -> object:
    """Coerce values to the Parquet schema types.  None passes through
    so null-valued columns survive."""
    if value is None:
        return None
    if column == "date" and isinstance(value, str):
        return date.fromisoformat(value)
    if column in ("source_eid", "target_eid", "num_mentions"):
        return int(value)  # type: ignore[arg-type]
    if column in ("goldstein", "avg_tone"):
        return float(value)  # type: ignore[arg-type]
    if column == "date":
        return value
    return str(value)


def resolve_entities(
    events: list[dict],
    country_map: dict[str, str],
    registry: _EntityRegistryProtocol,
) -> None:
    """In-place fill of source_eid / target_eid on events using the
    country_map and entity registry.  Unresolved countries leave the
    field as None.

    Note: ``registry`` must expose an ``eid_of(name) -> int | None``
    method.  The real ``EntityRegistry`` (aisim.engine.ecs) uses
    ``id_of()`` and raises ``KeyError`` on miss; wrap it with an
    adapter in Task 13 integration code.
    """
    for event in events:
        src_country = event.get("source_country")
        tgt_country = event.get("target_country")
        if src_country:
            name = country_map.get(src_country)
            event["source_eid"] = registry.eid_of(name) if name else None
        if tgt_country:
            name = country_map.get(tgt_country)
            event["target_eid"] = registry.eid_of(name) if name else None
