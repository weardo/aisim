from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.graph_store import GraphStore


_STRUCTURAL_EDGE_TABLES: tuple[str, ...] = (
    "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
    "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
)


@dataclass
class EntityDiff:
    eid: int
    component: str
    field: str
    value_a: float | str | bool | None
    value_b: float | str | bool | None
    delta: float | None = None


@dataclass
class EdgeDiff:
    edge_type: str
    source_eid: int
    target_eid: int
    field: str | None
    value_a: float | str | bool | None
    value_b: float | str | bool | None


@dataclass
class BranchDiff:
    divergence_tick: float
    compared_at_tick: float
    entity_diffs: list[EntityDiff] = field(default_factory=list)
    edge_diffs: list[EdgeDiff] = field(default_factory=list)
    event_count_a: int = 0
    event_count_b: int = 0


def _collect_edges(store: "GraphStore") -> dict[tuple[str, int, int], dict]:
    """Return {(edge_type, src, tgt): {field: value}} for all structural edges."""
    out: dict[tuple[str, int, int], dict] = {}
    for edge_type in _STRUCTURAL_EDGE_TABLES:
        result = store._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"RETURN a.eid, b.eid, r.*"
        )
        cols = result.get_column_names()
        while result.has_next():
            row = result.get_next()
            src = int(row[0])
            tgt = int(row[1])
            record: dict = {}
            for i, col in enumerate(cols):
                if col in ("a.eid", "b.eid"):
                    continue
                # Strip the "r." prefix from column names like "r.volume"
                stripped = col.split(".", 1)[-1]
                record[stripped] = row[i]
            out[(edge_type, src, tgt)] = record
    return out


def _collect_components(world_state: "WorldState") -> dict[tuple[int, str, str], object]:
    """Return {(eid, component_name, field_name): value} for all scalar component fields."""
    out: dict[tuple[int, str, str], object] = {}
    for eid, component in world_state.iter_all_components():
        comp_name = type(component).__name__
        if not dataclasses.is_dataclass(component):
            continue
        for f in dataclasses.fields(component):
            value = getattr(component, f.name, None)
            if isinstance(value, (bool, int, float, str)):
                out[(int(eid), comp_name, f.name)] = value
    return out


def compute_diff(
    store_a: "GraphStore",
    state_a: "WorldState",
    store_b: "GraphStore",
    state_b: "WorldState",
    compared_at_tick: float,
    divergence_tick: float = 0.0,
    event_count_a: int = 0,
    event_count_b: int = 0,
) -> BranchDiff:
    """Compute the structural diff between two branches.

    Walks all 8 structural edge tables and every scalar component field,
    producing EntityDiff and EdgeDiff lists. Missing edges/components are
    reported with value_b=None (or value_a=None for edge only in B).

    O(N) in the number of edges + component fields.
    """
    edges_a = _collect_edges(store_a)
    edges_b = _collect_edges(store_b)
    comps_a = _collect_components(state_a)
    comps_b = _collect_components(state_b)

    edge_diffs: list[EdgeDiff] = []
    for key in sorted(set(edges_a) | set(edges_b)):
        edge_type, src, tgt = key
        a_props = edges_a.get(key)
        b_props = edges_b.get(key)
        if a_props is None:
            # Edge exists only in B: emit one diff per field
            for f, v in sorted(b_props.items()):  # type: ignore[union-attr]
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, None, v))
            continue
        if b_props is None:
            # Edge exists only in A: emit one diff per field
            for f, v in sorted(a_props.items()):
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, v, None))
            continue
        # Both sides have the edge: report differing fields
        for f in sorted(set(a_props) | set(b_props)):
            av = a_props.get(f)
            bv = b_props.get(f)
            if av != bv:
                edge_diffs.append(EdgeDiff(edge_type, src, tgt, f, av, bv))

    entity_diffs: list[EntityDiff] = []
    for key in sorted(set(comps_a) | set(comps_b)):
        eid, comp, field_name = key
        av = comps_a.get(key)
        bv = comps_b.get(key)
        if av == bv:
            continue
        delta: float | None = None
        if isinstance(av, (int, float)) and isinstance(bv, (int, float)):
            delta = float(bv) - float(av)
        entity_diffs.append(EntityDiff(eid, comp, field_name, av, bv, delta))

    return BranchDiff(
        divergence_tick=divergence_tick,
        compared_at_tick=compared_at_tick,
        entity_diffs=entity_diffs,
        edge_diffs=edge_diffs,
        event_count_a=event_count_a,
        event_count_b=event_count_b,
    )
