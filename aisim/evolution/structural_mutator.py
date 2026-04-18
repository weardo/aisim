from __future__ import annotations

import os
from typing import TYPE_CHECKING

import yaml

from aisim.engine.event_bus import StateChange

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.engine.graph_store import GraphStore


# CAMEO code ranges → category.
_CAMEO_CATEGORY: dict[str, str] = {}
for code in ["050", "051", "052", "053", "054", "055", "056", "057"]:
    _CAMEO_CATEGORY[code] = "cooperation"
for code in ["070", "071", "072"]:
    _CAMEO_CATEGORY[code] = "aid"
for code in ["120", "121", "122", "125", "130", "131"]:
    _CAMEO_CATEGORY[code] = "reduce_relations"
for code in ["140", "141", "142", "143", "144", "145"]:
    _CAMEO_CATEGORY[code] = "protest"
for code in ["170", "171", "172", "173", "174", "175"]:
    _CAMEO_CATEGORY[code] = "sanction"
for code in ["180", "181", "182", "183", "184", "185", "186"]:
    _CAMEO_CATEGORY[code] = "assault"
for code in ["190", "191", "192", "193", "194", "195", "200"]:
    _CAMEO_CATEGORY[code] = "material_conflict"


_DEFAULT_COEFFICIENTS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "data", "gdelt", "mutation_coefficients.yaml",
)


def _goldstein_factor(goldstein: float) -> float:
    f = abs(float(goldstein)) / 10.0
    return max(0.1, min(1.0, f))


def _observation_confidence(num_mentions: int) -> float:
    import math
    if num_mentions <= 0:
        return 0.0
    return min(math.log(1 + num_mentions) / math.log(101), 1.0)


class StructuralMutator:
    def __init__(self, coefficients_path: str | None = None) -> None:
        path = coefficients_path or _DEFAULT_COEFFICIENTS_PATH
        with open(path) as f:
            self._base_delta: dict[str, float] = yaml.safe_load(f)

    def apply(
        self,
        event: SimEvent,
        graph: GraphStore,
        world_state: WorldState | None,
        tick: float,
        event_id: int,
    ) -> list[StateChange]:
        if event.source is None or event.target is None:
            return []
        cameo = str(event.payload.get("cameo_code", ""))
        category = _CAMEO_CATEGORY.get(cameo)
        if category is None:
            return []
        goldstein = float(event.payload.get("goldstein_scale", 0.0))
        num_mentions = int(event.payload.get("num_mentions", 1))
        delta = self._base_delta[category] * _goldstein_factor(goldstein)
        confidence = _observation_confidence(num_mentions)
        handler = getattr(self, f"_handle_{category}")
        return handler(
            graph=graph, source=event.source, target=event.target,
            delta=delta, confidence=confidence, tick=tick, event_id=event_id,
        )

    def _handle_cooperation(self, *, graph, source, target, delta, confidence,
                            tick, event_id):
        return self._bump_trades_or_alliance(graph, source, target, delta,
                                             tick, event_id)

    def _handle_aid(self, *, graph, source, target, delta, confidence,
                    tick, event_id):
        return self._bump_edge(
            graph, "INFLUENCES", source, target, "strength", +delta,
            initial_props={
                "influence_type": "aid", "strength": delta,
                "weight": 1.0, "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _handle_sanction(self, *, graph, source, target, delta, confidence,
                         tick, event_id):
        return self._bump_edge(
            graph, "SANCTIONS", source, target, "weight", +delta,
            initial_props={
                "severity": "moderate", "target_sectors": "",
                "weight": delta, "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _handle_reduce_relations(self, *, graph, source, target, delta,
                                 confidence, tick, event_id):
        return self._bump_edge(
            graph, "RIVALS", source, target, "tension", +0.5 * delta,
            initial_props={
                "tension": 0.5 * delta, "weight": 0.3, "immutable": False,
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _handle_protest(self, *, graph, source, target, delta, confidence,
                        tick, event_id):
        if source == target:
            return []
        return self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={
                "tension": delta, "weight": 0.3, "immutable": False,
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _handle_assault(self, *, graph, source, target, delta, confidence,
                        tick, event_id):
        changes = []
        changes.extend(self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={
                "tension": delta, "weight": 0.3, "immutable": False,
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        ))
        changes.extend(self._multiplicative_adjust(
            graph, "TRADES_WITH", source, target, "volume",
            1.0 - delta / 2, tick=tick, event_id=event_id,
        ))
        return changes

    def _handle_material_conflict(self, *, graph, source, target, delta,
                                  confidence, tick, event_id):
        changes = []
        changes.extend(self._bump_edge(
            graph, "RIVALS", source, target, "tension", +delta,
            initial_props={
                "tension": delta, "weight": 0.3, "immutable": False,
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        ))
        changes.extend(self._multiplicative_adjust(
            graph, "TRADES_WITH", source, target, "volume",
            1.0 - delta, tick=tick, event_id=event_id,
        ))
        return changes

    def _bump_edge(
        self,
        graph: GraphStore,
        edge_type: str,
        source: int,
        target: int,
        field: str,
        delta: float,
        *,
        initial_props: dict,
        tick: float,
        event_id: int,
    ) -> list[StateChange]:
        if graph.has_edge(edge_type, source, target):
            old = self._get_edge_field(graph, edge_type, source, target, field)
            new_value = min(old + delta, 1.0)
            graph.update_edge(edge_type, source, target, {field: new_value},
                              tick=tick, event_id=event_id)
            return [StateChange(
                tick=tick, entity_id=target, component="GraphStore",
                field=f"{edge_type}.{field}",
                old_value=old, new_value=new_value,
                domain="gdelt", trigger=f"gdelt:{edge_type}",
                caused_by=[str(event_id)],
            )]
        else:
            graph.add_edge(edge_type, source, target, initial_props,
                           tick=tick, event_id=event_id)
            return [StateChange(
                tick=tick, entity_id=target, component="GraphStore",
                field=f"{edge_type}.created",
                old_value=None, new_value=initial_props.get(field),
                domain="gdelt", trigger=f"gdelt:{edge_type}_create",
                caused_by=[str(event_id)],
            )]

    def _multiplicative_adjust(
        self,
        graph: GraphStore,
        edge_type: str,
        source: int,
        target: int,
        field: str,
        multiplier: float,
        *,
        tick: float,
        event_id: int,
    ) -> list[StateChange]:
        if not graph.has_edge(edge_type, source, target):
            return []
        old = self._get_edge_field(graph, edge_type, source, target, field)
        new_value = old * multiplier
        graph.update_edge(edge_type, source, target, {field: new_value},
                          tick=tick, event_id=event_id)
        return [StateChange(
            tick=tick, entity_id=target, component="GraphStore",
            field=f"{edge_type}.{field}",
            old_value=old, new_value=new_value,
            domain="gdelt", trigger=f"gdelt:{edge_type}_multiply",
            caused_by=[str(event_id)],
        )]

    def _bump_trades_or_alliance(
        self,
        graph: GraphStore,
        source: int,
        target: int,
        delta: float,
        tick: float,
        event_id: int,
    ) -> list[StateChange]:
        if graph.has_edge("TRADES_WITH", source, target):
            return self._bump_edge(
                graph, "TRADES_WITH", source, target, "weight", +delta,
                initial_props={}, tick=tick, event_id=event_id,
            )
        if graph.has_edge("ALLIED_WITH", source, target):
            return self._bump_edge(
                graph, "ALLIED_WITH", source, target, "strength", +delta,
                initial_props={}, tick=tick, event_id=event_id,
            )
        return self._bump_edge(
            graph, "TRADES_WITH", source, target, "weight", +delta,
            initial_props={
                "volume": 0.0, "tariff_rate": 0.0, "dependency_score": 0.0,
                "weight": delta, "transfer_fn": "linear", "sectors": "",
                "created_tick": tick, "updated_tick": tick,
            },
            tick=tick, event_id=event_id,
        )

    def _get_edge_field(
        self,
        graph: GraphStore,
        edge_type: str,
        source: int,
        target: int,
        field: str,
    ) -> float:
        result = graph._conn.execute(
            f"MATCH (:Entity {{eid:{int(source)}}})-[r:{edge_type}]->"
            f"(:Entity {{eid:{int(target)}}}) RETURN r.{field}"
        )
        if result.has_next():
            return float(result.get_next()[0])
        return 0.0
