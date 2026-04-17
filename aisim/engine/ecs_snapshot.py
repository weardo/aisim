from __future__ import annotations

import dataclasses
import warnings
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq

import aisim.components as _components_pkg

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState


def _build_component_registry() -> dict[str, type]:
    """Map component class name -> class object by iterating the
    aisim.components package public exports. Built once at module import."""
    registry: dict[str, type] = {}
    for name in getattr(_components_pkg, "__all__", []):
        obj = getattr(_components_pkg, name, None)
        if isinstance(obj, type):
            registry[name] = obj
    # Fallback: if __all__ wasn't defined, walk module attributes
    if not registry:
        for name in dir(_components_pkg):
            if name.startswith("_"):
                continue
            obj = getattr(_components_pkg, name)
            if isinstance(obj, type):
                registry[name] = obj
    return registry


_COMPONENT_REGISTRY: dict[str, type] = _build_component_registry()


def _classify_value(value: object) -> tuple[float | None, str | None, bool | None] | None:
    """Return (value_num, value_str, value_bool) with exactly one set,
    or None if the value is a dict/list/unsupported type (caller skips)."""
    if isinstance(value, bool):
        return (None, None, value)
    if isinstance(value, (int, float)):
        return (float(value), None, None)
    if isinstance(value, str):
        return (None, value, None)
    return None


def _component_to_dict(component: object) -> dict | None:
    """Convert a component to a field->value dict.

    Supports plain dataclasses. Returns None if the object is not a
    recognised component type."""
    if dataclasses.is_dataclass(component) and not isinstance(component, type):
        # Use fields() + getattr to avoid dataclasses.asdict() recursing into
        # nested dicts/lists — we want the raw values so _classify_value can
        # detect and skip them.
        return {
            f.name: getattr(component, f.name)
            for f in dataclasses.fields(component)  # type: ignore[arg-type]
        }
    return None


def write(world_state: "WorldState", path: str, tick: float) -> None:
    """Serialize every scalar component field of every entity in
    world_state to a Parquet file at `path`. Dict/list fields are
    skipped with a warning once per (component, field) pair.
    """
    rows: list[dict] = []
    skipped_reported: set[tuple[str, str]] = set()

    for eid, component in world_state.iter_all_components():
        comp_name = type(component).__name__
        field_dict = _component_to_dict(component)
        if field_dict is None:
            continue  # not a recognised component; skip
        for field, value in field_dict.items():
            classified = _classify_value(value)
            if classified is None:
                key = (comp_name, field)
                if key not in skipped_reported:
                    warnings.warn(
                        f"ecs_snapshot: skipping non-scalar field "
                        f"{comp_name}.{field} (type={type(value).__name__})",
                        stacklevel=2,
                    )
                    skipped_reported.add(key)
                continue
            value_num, value_str, value_bool = classified
            rows.append({
                "eid": int(eid),
                "component": comp_name,
                "field": field,
                "value_num": value_num,
                "value_str": value_str,
                "value_bool": value_bool,
                "tick": float(tick),
            })

    if not rows:
        # Write an empty marker table so the tick is still discoverable.
        table = pa.table({
            "eid": pa.array([], type=pa.int64()),
            "component": pa.array([], type=pa.string()),
            "field": pa.array([], type=pa.string()),
            "value_num": pa.array([], type=pa.float64()),
            "value_str": pa.array([], type=pa.string()),
            "value_bool": pa.array([], type=pa.bool_()),
            "tick": pa.array([], type=pa.float64()),
        })
    else:
        table = pa.Table.from_pylist(rows)
    pq.write_table(table, path)


def load(path: str, world_state: "WorldState") -> None:
    """Hydrate components on already-existing entities in world_state
    from the Parquet file at `path`. Unknown component names are skipped
    with a warning (forward-compat)."""
    table = pq.read_table(path)
    records = table.to_pylist()

    grouped: dict[int, dict[str, dict[str, object]]] = {}
    for row in records:
        eid = int(row["eid"])
        comp = row["component"]
        value = (
            row["value_num"] if row["value_num"] is not None
            else row["value_str"] if row["value_str"] is not None
            else row["value_bool"]
        )
        grouped.setdefault(eid, {}).setdefault(comp, {})[row["field"]] = value

    unknown_warned: set[str] = set()
    for eid, comp_dict in grouped.items():
        for comp_name, fields in comp_dict.items():
            component_cls = _COMPONENT_REGISTRY.get(comp_name)
            if component_cls is None:
                if comp_name not in unknown_warned:
                    warnings.warn(
                        f"ecs_snapshot: unknown component '{comp_name}' "
                        f"in checkpoint; skipping (forward-compat)",
                        stacklevel=2,
                    )
                    unknown_warned.add(comp_name)
                continue
            # Restore int fields that were stored as float
            if dataclasses.is_dataclass(component_cls):
                for f in dataclasses.fields(component_cls):
                    if f.name in fields and f.type is int and isinstance(fields[f.name], float):
                        fields[f.name] = int(fields[f.name])
            try:
                component = component_cls(**fields)
            except Exception as exc:
                warnings.warn(
                    f"ecs_snapshot: failed to construct {comp_name} "
                    f"for eid={eid}: {exc}",
                    stacklevel=2,
                )
                continue
            world_state.add_component(eid, component)
