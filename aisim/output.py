from __future__ import annotations

import csv
from typing import TextIO

from aisim.engine.event_bus import StateChange

_FIELDS = ["tick", "entity_id", "component", "field", "old_value", "new_value", "domain", "trigger"]


class CSVRecorder:
    def __init__(self, path: str) -> None:
        self._file: TextIO = open(path, "w", newline="")
        self._writer = csv.DictWriter(self._file, fieldnames=_FIELDS)
        self._writer.writeheader()

    def record(self, change: StateChange) -> None:
        self._writer.writerow({
            "tick": change.tick, "entity_id": change.entity_id,
            "component": change.component, "field": change.field,
            "old_value": change.old_value, "new_value": change.new_value,
            "domain": change.domain, "trigger": change.trigger,
        })

    def record_many(self, changes: list[StateChange]) -> None:
        for c in changes:
            self.record(c)

    def close(self) -> None:
        self._file.close()
