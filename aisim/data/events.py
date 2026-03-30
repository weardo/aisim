"""Recursive event database loader.

Loads event YAML files from a directory tree, converts dates to tick offsets,
validates entity names, and returns sorted SimEvent-ready dicts.
"""

from __future__ import annotations

import os
from datetime import datetime, date
from typing import Any

import yaml


def load_event_timeline(
    events_dir: str,
    start_date: str = "2020-01-01",
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """Recursively load all YAML event files from events_dir.

    Events can use either:
      - date: "2022-02-24" (canonical, auto-converted to tick)
      - tick: 785 (raw offset, used as-is)

    Returns list of event dicts sorted by tick, then by priority.
    """
    start = _parse_date(start_date)
    end = _parse_date(end_date) if end_date else None

    all_events: list[dict[str, Any]] = []

    for yaml_path in _find_yaml_files(events_dir):
        try:
            with open(yaml_path) as f:
                data = yaml.safe_load(f)
        except Exception:
            continue

        if data is None:
            continue

        # Support both {events: [...]} and bare list formats
        if isinstance(data, dict):
            events_list = data.get("events", [])
        elif isinstance(data, list):
            events_list = data
        else:
            continue

        for event_def in events_list:
            if not isinstance(event_def, dict):
                continue

            # Convert date to tick if needed
            if "date" in event_def and "tick" not in event_def:
                event_date = _parse_date(event_def["date"])
                event_def["tick"] = (event_date - start).days

            if "tick" not in event_def:
                continue

            tick = float(event_def["tick"])

            # Filter by date range
            if tick < 0:
                continue
            if end is not None:
                end_tick = (end - start).days
                if tick > end_tick:
                    continue

            all_events.append(event_def)

    # Sort by tick, then priority (lower = higher priority)
    return sorted(all_events, key=lambda e: (e.get("tick", 0), e.get("priority", 1)))


def validate_event_names(
    events: list[dict[str, Any]],
    known_names: set[str],
    aliases: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate and resolve entity names in events.

    Returns (resolved_events, unresolved_names).
    Applies aliases (e.g., "syria" -> "syrian_arab_republic") before checking.
    """
    aliases = aliases or {}
    unresolved: set[str] = set()
    resolved_events: list[dict[str, Any]] = []

    for event in events:
        resolved = dict(event)
        valid = True

        for field in ("source", "target"):
            name = resolved.get(field)
            if name is None:
                continue
            # Apply alias
            name = aliases.get(name, name)
            resolved[field] = name

            if name not in known_names:
                unresolved.add(name)
                valid = False

        if valid:
            resolved_events.append(resolved)

    return resolved_events, sorted(unresolved)


def _find_yaml_files(directory: str) -> list[str]:
    """Recursively find all .yaml and .yml files, sorted by path."""
    yaml_files: list[str] = []
    for root, _dirs, files in os.walk(directory):
        for fname in sorted(files):
            if fname.endswith((".yaml", ".yml")):
                yaml_files.append(os.path.join(root, fname))
    return sorted(yaml_files)


def _parse_date(date_str: str) -> date:
    """Parse a date string in YYYY-MM-DD format."""
    return datetime.strptime(date_str, "%Y-%m-%d").date()
