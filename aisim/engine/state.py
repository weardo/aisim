from __future__ import annotations

import copy
from dataclasses import fields as dataclass_fields
from typing import Any

from aisim.engine.ecs import WorldState

Snapshot = dict[int, dict[str, dict[str, Any]]]


def snapshot_world(world: WorldState) -> Snapshot:
    """Capture full world state as a nested dict (deep copy)."""
    snap: Snapshot = {}
    world._activate()
    import esper
    for eid, comp_dict in esper._entities.items():
        snap[eid] = {}
        for comp_type, comp in comp_dict.items():
            comp_name = comp_type.__name__
            try:
                snap[eid][comp_name] = {
                    f.name: copy.deepcopy(getattr(comp, f.name))
                    for f in dataclass_fields(comp)
                }
            except TypeError:
                pass
    return snap


def restore_world(world: WorldState, snap: Snapshot) -> None:
    """Restore world state from a snapshot."""
    world._activate()
    import esper
    for eid, components in snap.items():
        for comp_name, field_values in components.items():
            for comp_type, comp in esper._entities.get(eid, {}).items():
                if comp_type.__name__ == comp_name:
                    for fname, fval in field_values.items():
                        setattr(comp, fname, copy.deepcopy(fval))
                    break


def diff_snapshots(snap1: Snapshot, snap2: Snapshot) -> list[dict[str, Any]]:
    """Compare two snapshots. Returns list of changed fields."""
    diffs: list[dict[str, Any]] = []
    all_eids = set(snap1.keys()) | set(snap2.keys())
    for eid in sorted(all_eids):
        comps1 = snap1.get(eid, {})
        comps2 = snap2.get(eid, {})
        for comp_name in sorted(set(comps1.keys()) | set(comps2.keys())):
            fields1 = comps1.get(comp_name, {})
            fields2 = comps2.get(comp_name, {})
            for fname in sorted(set(fields1.keys()) | set(fields2.keys())):
                v1 = fields1.get(fname)
                v2 = fields2.get(fname)
                if v1 != v2:
                    diffs.append({
                        "entity_id": eid,
                        "component": comp_name,
                        "field": fname,
                        "old": v1,
                        "new": v2,
                    })
    return diffs
