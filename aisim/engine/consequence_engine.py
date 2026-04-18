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

# Phase 6: per-component horizon scaling
_COMPONENT_SCALE: dict[str, float] = {
    "Finance": 0.5, "Media": 0.5, "Social": 0.5, "BehaviorProfile": 0.5,
    "Economy": 1.0, "Regulatory": 1.0, "Energy": 1.0, "Corporate": 1.0,
    "Military": 2.0, "Demographics": 2.0, "Technology": 2.0,
    "Climate": 5.0, "HistoricalContext": 5.0,
}

_BASE_HORIZON: dict[str, int] = {"short": 7, "medium": 30, "long": 180}


def _pending_until_tick(created_tick: float, horizon_category: str,
                        component: str) -> tuple[float, int]:
    base_days = _BASE_HORIZON.get(horizon_category, 30)
    scale = _COMPONENT_SCALE.get(component, 1.0)
    horizon_days = int(base_days * scale)
    return created_tick + horizon_days, horizon_days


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
        accuracy_db=None,
    ) -> None:
        self._domains_by_name: dict[str, "Domain"] = {d.name: d for d in domains}
        self._name_of = entity_name_lookup
        self._classifier = PathClassifier()
        self.max_depth = max_depth
        self.min_weight = min_weight
        self.confidence_floor = confidence_floor
        self._accuracy_db = accuracy_db
        self._accuracy_cache: dict[str, float] = {}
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

    def _weight_confidence(self, base: float, path_signature: str | None) -> float:
        """Multiply base confidence by historical accuracy (FastLearner rollup).
        Falls back: path_signature → leading edge_type → 1.0 (unchanged)."""
        if self._accuracy_db is None or not path_signature:
            return base
        if path_signature in self._accuracy_cache:
            return base * self._accuracy_cache[path_signature]

        # Primary: path_signature level
        row = self._accuracy_db.execute(
            "SELECT CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) "
            "FROM path_signature_counts "
            "WHERE path_signature = ? AND confirmed + missed >= 10",
            [path_signature],
        ).fetchone()
        accuracy = row[0] if row and row[0] is not None else None

        # Fallback: leading edge type
        if accuracy is None:
            leading = path_signature.split("|", 1)[0]
            try:
                row = self._accuracy_db.execute(
                    "SELECT CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) "
                    "FROM edge_type_counts "
                    "WHERE edge_type = ? AND confirmed + missed >= 10",
                    [leading],
                ).fetchone()
                accuracy = row[0] if row and row[0] is not None else 1.0
            except Exception:
                accuracy = 1.0

        self._accuracy_cache[path_signature] = accuracy
        return base * accuracy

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
        prediction_rows: list[dict] = []
        for c in best.values():
            cmap.add_consequence(c)
            self._apply_to_esper(world, c)
            horizon_category = c.horizon if c.horizon in _BASE_HORIZON else "medium"
            pending_until, horizon_days = _pending_until_tick(
                created_tick=event.time,
                horizon_category=horizon_category,
                component=c.component,
            )
            path_sig = c.path[0] if c.path else ""
            # Phase 6 Task 10: weight confidence by historical accuracy
            confidence_weighted = self._weight_confidence(
                c.confidence, path_sig,
            )
            affects_rows.append({
                "event_id": event.event_id,
                "target_eid": c.entity_eid,
                "impact": c.impact,
                "component": c.component,
                "field": c.field,
                "horizon": horizon_category,
                "confidence": confidence_weighted,
                "hop_depth": c.hop_depth,
                "path_signature": path_sig,
            })
            prediction_rows.append({
                "source_event_id": event.event_id,
                "target_eid": c.entity_eid,
                "component": c.component,
                "field": c.field,
                "impact": c.impact,
                "horizon_days": horizon_days,
                "confidence": confidence_weighted,
                "path_signature": path_sig,
                "created_tick": event.time,
                "pending_until_tick": pending_until,
            })
        if affects_rows:
            graph.bulk_create_affects(affects_rows)
            graph.bulk_create_predictions(prediction_rows)
        return cmap

    def cascade(
        self,
        event: "SimEvent",
        graph: "GraphStore",
    ) -> None:
        """Graph-layer cascade: traverse all reachable edges from the event
        target and persist AFFECTS + paired Prediction nodes.

        Unlike ``process()``, this method does not require a WorldState and
        does not apply deltas to Esper components. It uses all traversable
        edge types regardless of domain-specific effect computation capability.
        Impact is derived purely from path-weight attenuation.

        A Prediction node is created for every AFFECTS edge written.
        """
        if event.event_id is None:
            return

        # For cascade(), traverse outward from the *source* of the event
        # (i.e. what the source entity touches) so that downstream entities
        # reachable from the originating actor are discovered.  Fall back to
        # the event target if no source is set.
        origin_eid = event.source if event.source is not None else event.target
        if origin_eid is None:
            return

        paths = graph.cascade_query(
            origin_eid=origin_eid,
            max_depth=self.max_depth,
            min_weight=self.min_weight,
            edge_type_filter=self._relevant_edge_types or None,
        )

        # Deduplicate: keep strongest-magnitude per (affected_eid, component, field).
        # Since we have no domain effect computation here we use a generic
        # component "Cascade" and field "impact" keyed on (affected_eid, depth).
        # Each unique path gives one AFFECTS row (keyed on affected_eid+depth).
        seen: set[tuple[int, int]] = set()
        affects_rows: list[dict] = []
        prediction_rows: list[dict] = []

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

            key = (affected_eid, depth)
            if key in seen:
                continue
            seen.add(key)

            horizon_raw = _classify_horizon(depth)
            horizon_category = horizon_raw if horizon_raw in _BASE_HORIZON else "medium"
            component = "Cascade"
            field = "impact"
            pending_until, horizon_days = _pending_until_tick(
                created_tick=event.time,
                horizon_category=horizon_category,
                component=component,
            )
            signature = _path_signature(p["node_chain"], rel_types, self._name_of)
            impact = -attenuation  # default: negative impact (shock propagation)

            affects_rows.append({
                "event_id": event.event_id,
                "target_eid": affected_eid,
                "impact": impact,
                "component": component,
                "field": field,
                "horizon": horizon_category,
                "confidence": confidence,
                "hop_depth": depth,
                "path_signature": signature,
            })
            prediction_rows.append({
                "source_event_id": event.event_id,
                "target_eid": affected_eid,
                "component": component,
                "field": field,
                "impact": impact,
                "horizon_days": horizon_days,
                "confidence": confidence,
                "path_signature": signature,
                "created_tick": event.time,
                "pending_until_tick": pending_until,
            })

        if affects_rows:
            graph.bulk_create_affects(affects_rows)
            graph.bulk_create_predictions(prediction_rows)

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
