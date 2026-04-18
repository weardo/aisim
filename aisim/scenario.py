from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass
class Scenario:
    name: str
    start_date: str
    duration_ticks: int
    base_data: str
    events: list[dict[str, Any]] = field(default_factory=list)
    overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    outputs: list[dict[str, Any]] = field(default_factory=list)
    # Replay fields (optional, backward compatible)
    event_database: str | None = None  # path to events directory
    # Branch fields (optional, written by BranchManager when forking)
    fork_from: float | None = None   # tick at which this branch was forked
    base_branch: str | None = None   # branch ID this was forked from
    # Archive fields (optional, Phase 6)
    event_archive: str | None = None   # NEW: Phase 6
    date_range: list[str] | None = None   # NEW: Phase 6 (YYYY-MM-DD strings)

    @classmethod
    def load(cls, path: str) -> Scenario:
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls(
            name=data["name"],
            start_date=data.get("start_date", "2026-01-01"),
            duration_ticks=data.get("duration_ticks", 365),
            base_data=data.get("base_data", "data/world_2026"),
            events=data.get("events", []),
            overrides=data.get("overrides", {}),
            outputs=data.get("outputs", []),
            event_database=data.get("event_database", None),
            fork_from=data.get("fork_from", None),
            base_branch=data.get("base_branch", None),
            event_archive=data.get("event_archive", None),
            date_range=data.get("date_range", None),
        )
