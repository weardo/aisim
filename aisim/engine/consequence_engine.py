from __future__ import annotations

from functools import reduce
from operator import mul
from typing import Callable, TYPE_CHECKING

from aisim.engine.consequence_map import (
    AttributeEffect,
    Consequence,
    ConsequenceMap,
)
from aisim.engine.path_classifier import PathClassifier

if TYPE_CHECKING:
    from aisim.domains.base import Domain
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.engine.graph_store import GraphStore


def _classify_horizon(hop_depth: int) -> str:
    if hop_depth <= 1:
        return "immediate"
    if hop_depth == 2:
        return "medium"
    return "long"


def _base_confidence(hop_depth: int) -> float:
    """Prior confidence before path-weight attenuation."""
    # hop 0-1 -> 0.9, hop 2 -> 0.6, hop 3 -> 0.4, hop 4+ -> 0.25
    return {0: 0.9, 1: 0.9, 2: 0.6, 3: 0.4}.get(hop_depth, 0.25)


def _path_signature(
    node_chain: list[int],
    rel_types: list[str],
    name_of: Callable[[int], str],
) -> str:
    """Serialize a path as 'usa-[TRADES_WITH]->china-[SUPPLIES]->japan'."""
    if not node_chain:
        return ""
    parts = [name_of(node_chain[0])]
    for i, rt in enumerate(rel_types):
        parts.append(f"-[{rt}]->")
        if i + 1 < len(node_chain):
            parts.append(name_of(node_chain[i + 1]))
    return "".join(parts)


class ConsequenceEngine:
    """Orchestrates multi-hop cascade discovery for a discrete event.

    Responsibilities:
      1. Cascade traversal via GraphStore.cascade_query.
      2. Delegate per-attribute effect computation to domains via their
         compute_cascade_effect method.
      3. Apply surviving effects to Esper ECS.
      4. Write AFFECTS edges into Kuzu.
      5. Return a ConsequenceMap suitable for both the main simulation
         loop and an analyst-facing API.

    Not responsible for: scheduled events (those go through
    ScheduledEventDispatcher); direct handle_event mutations (those run
    before the engine -- the engine only discovers cascade downstream of
    whatever handle_event already set up).
    """

    def __init__(
        self,
        domains: list["Domain"],
        entity_name_lookup: Callable[[int], str],
        max_depth: int = 5,
        min_weight: float = 0.05,
        confidence_floor: float = 0.01,
    ) -> None:
        self._domains_by_name: dict[str, "Domain"] = {d.name: d for d in domains}
        self._name_of = entity_name_lookup
        self._classifier = PathClassifier()
        self.max_depth = max_depth
        self.min_weight = min_weight
        self.confidence_floor = confidence_floor
        # Precompute the edge types this engine's domains can produce
        # effects for. Restricts cascade_query to edges that matter,
        # avoiding combinatorial explosion through edge types no domain
        # actually handles. Only domains that actually implement
        # compute_cascade_effect contribute — domains that inherit the
        # Protocol stub (and would raise AttributeError at call time)
        # are excluded so the filter reflects real capability.
        implementers = {
            name for name, domain in self._domains_by_name.items()
            if hasattr(type(domain), "compute_cascade_effect")
        }
        self._relevant_edge_types = self._classifier.relevant_edge_types(
            implementers
        )

    def process(
        self,
        event: "SimEvent",
        graph: "GraphStore",
        world: "WorldState",
    ) -> ConsequenceMap:
        source_name = self._name_of(event.source) if event.source else ""
        target_name = self._name_of(event.target) if event.target else None
        cmap = ConsequenceMap(
            event_id=event.event_id or 0,
            event_type=event.event_type,
            source=source_name,
            target=target_name,
            tick=event.time,
        )
        if event.event_id is None:
            # Without a persisted Event node we can't write AFFECTS edges,
            # so skip cascade discovery entirely.
            return cmap

        origin_eid = event.target if event.target is not None else event.source
        if origin_eid is None:
            return cmap

        paths = graph.cascade_query(
            origin_eid=origin_eid,
            max_depth=self.max_depth,
            min_weight=self.min_weight,
            edge_type_filter=self._relevant_edge_types,
        )

        # Collect per-(entity, component, field) candidates. When multiple
        # paths target the same slot, the strongest-magnitude survives.
        best: dict[tuple[int, str, str], Consequence] = {}

        for p in paths:
            affected_eid = p["affected_eid"]
            rel_types = p["rel_types"]
            weights = p["weights"]
            depth = p["depth"]
            if not weights:
                continue
            attenuation = reduce(mul, weights, 1.0)
            base_conf = _base_confidence(depth)
            confidence = base_conf * attenuation
            if confidence < self.confidence_floor:
                continue
            domain_names = self._classifier.domains_for(rel_types)
            if not domain_names:
                continue
            path_as_tuples = [
                (rt, {"weight": w}) for rt, w in zip(rel_types, weights)
            ]
            signature = _path_signature(p["node_chain"], rel_types, self._name_of)

            for dname in domain_names:
                domain = self._domains_by_name.get(dname)
                if domain is None:
                    continue
                try:
                    effects = domain.compute_cascade_effect(
                        entity_eid=affected_eid,
                        path=path_as_tuples,
                        attenuation=attenuation,
                        event=event,
                        world=world,
                    )
                except AttributeError:
                    # Domain didn't implement the method -- treat as no-op.
                    effects = []
                for eff in effects:
                    cand = Consequence(
                        entity_eid=affected_eid,
                        entity_name=self._name_of(affected_eid),
                        component=eff.component,
                        field=eff.field,
                        impact=eff.delta,
                        direction="increase" if eff.delta > 0 else "decrease",
                        horizon=eff.horizon or _classify_horizon(depth),
                        confidence=confidence,
                        hop_depth=depth,
                        path=[signature],
                        domains_involved=[dname],
                    )
                    key = (affected_eid, eff.component, eff.field)
                    incumbent = best.get(key)
                    if incumbent is None or abs(cand.impact) > abs(incumbent.impact):
                        best[key] = cand

        # Apply consequences to Esper state + buffer AFFECTS edge rows.
        affects_rows: list[dict] = []
        for c in best.values():
            cmap.add_consequence(c)
            self._apply_to_esper(world, c)
            affects_rows.append({
                "event_id": event.event_id,
                "target_eid": c.entity_eid,
                "impact": c.impact,
                "component": c.component,
                "field": c.field,
                "horizon": c.horizon,
                "confidence": c.confidence,
                "hop_depth": c.hop_depth,
                "path_signature": c.path[0] if c.path else "",
            })
        if affects_rows:
            graph.bulk_create_affects(affects_rows)
        return cmap

    @staticmethod
    def _apply_to_esper(world: "WorldState", c: Consequence) -> None:
        """Apply an attribute delta to an Esper component. GDP etc. are
        stored as floats, so the delta is interpreted as a fractional
        change (delta=-0.05 means -5%)."""
        # Minimal component-name -> type map. Extend as more domains
        # participate in cascade analysis in future phases.
        from aisim.components.economy import Economy
        type_map = {"Economy": Economy}
        comp_type = type_map.get(c.component)
        if comp_type is None:
            return
        comp = world.get_component(c.entity_eid, comp_type)
        if comp is None:
            return
        current = getattr(comp, c.field, None)
        if current is None or not isinstance(current, (int, float)):
            return
        setattr(comp, c.field, current * (1.0 + c.impact))
