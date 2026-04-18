from __future__ import annotations

from typing import TYPE_CHECKING

from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.history import HistoricalContext
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore

_TENSION_INCREASE = {"light": 0.05, "moderate": 0.15, "heavy": 0.3}
_TENSION_DECAY_RATE = 0.02  # per day


class GeopoliticsDomain:
    name = "geopolitics"
    owns: list[type] = []
    reads = [Economy, BehaviorProfile, Military]
    event_types = {
        "sanction_imposed", "war_declared", "treaty_signed",
        "protest", "social_crisis", "military_crisis",
        "coup", "regime_change",
    }
    heartbeat_interval = 7.0

    def __init__(self) -> None:
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid: int, event_type: str, current_time: float, cooldown: float = 30.0) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore | None" = None,
    ) -> list[StateChange]:
        # military_crisis only mutates BehaviorProfile, no graph needed.
        if event.event_type == "military_crisis":
            return self._handle_military_crisis(event, world)
        # All other events mutate graph state — skip cleanly if no graph.
        if graph is None:
            return []
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world, graph)
        if event.event_type in ("protest", "social_crisis"):
            return self._handle_internal_instability(event, world, graph)
        if event.event_type in ("coup", "regime_change"):
            return self._handle_political_upheaval(event, world, graph)
        return []

    def _handle_sanction(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        source, target = event.source, event.target
        if source is None or target is None:
            return changes
        severity = event.payload.get("severity", "moderate")
        tension_delta = _TENSION_INCREASE.get(severity, 0.15)

        old_tension = graph.get_tension(target, source)
        new_tension = min(old_tension + tension_delta, 1.0)
        graph.set_tension(
            target, source, new_tension,
            tick=event.time, event_id=event.event_id,
        )
        changes.append(StateChange(
            tick=event.time, entity_id=target,
            component="GraphStore", field="tension",
            old_value=old_tension, new_value=new_tension,
            domain=self.name, trigger=f"event:{event.event_type}",
            caused_by=event.caused_by,
        ))

        # Register the SANCTIONS edge if not already present.
        if not graph.has_edge("SANCTIONS", source, target):
            graph.add_edge(
                "SANCTIONS",
                source,
                target,
                {
                    "severity": severity,
                    "target_sectors": "",
                    "weight": 1.0,
                    "created_tick": event.time,
                    "updated_tick": event.time,
                },
                tick=event.time, event_id=event.event_id,
            )

        return changes

    def _handle_internal_instability(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        source = event.source
        if source is None:
            return changes
        # Rivals see opportunity — tension rises with rivals
        for rival in graph.get_rivals(source):
            old = graph.get_tension(rival, source)
            new_tension = min(old + 0.05, 1.0)
            graph.set_tension(
                rival, source, new_tension,
                tick=event.time, event_id=event.event_id,
            )
            if new_tension != old:
                changes.append(StateChange(
                    tick=event.time, entity_id=rival,
                    component="GraphStore", field="tension",
                    old_value=old, new_value=new_tension,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def _handle_military_crisis(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        # Weak military during conflict → diplomatic pressure, potential ceasefire
        profile = world.get_component(event.source, BehaviorProfile)
        if profile is not None:
            old = profile.aggression
            profile.aggression = max(profile.aggression - 0.05, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source,
                component="BehaviorProfile", field="aggression",
                old_value=old, new_value=profile.aggression,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_political_upheaval(
        self,
        event: SimEvent,
        world: WorldState,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        source = event.source
        if source is None:
            return changes
        tensions = graph.get_all_tensions(source)
        for other_id, old in tensions.items():
            new_tension = min(old + 0.2, 1.0)
            if new_tension != old:
                graph.set_tension(
                    source, other_id, new_tension,
                    tick=event.time, event_id=event.event_id,
                )
                changes.append(StateChange(
                    tick=event.time, entity_id=source,
                    component="GraphStore", field="tension",
                    old_value=old, new_value=new_tension,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
        return changes

    def update_continuous(
        self,
        world: WorldState,
        dt: float,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []

        # Bulk-load all non-immutable RIVALS tensions once (via GraphCache).
        # get_all_tensions_map excludes immutable edges at the SQL level so we
        # only see edges eligible for decay.
        tensions_by_source = graph.get_all_tensions_map(include_immutable=False)
        if not tensions_by_source:
            return changes

        decay = _TENSION_DECAY_RATE * dt

        # Collect updates; apply them as a single UNWIND batch at the end
        # instead of one set_tension call per edge.
        batched_updates: list[tuple[int, int, float, bool]] = []

        for eid, rivals in tensions_by_source.items():
            # Historical grievance floor
            hist = world.get_component(eid, HistoricalContext)
            grievance_floor = sum(hist.grievances.values()) * 0.05 if hist is not None else 0.0

            # Military deterrence bonus
            mil = world.get_component(eid, Military)
            deterrence = (
                mil.strength * world.coefficients.deterrence_decay_bonus * dt
                if mil is not None and mil.strength > 0.5
                else 0.0
            )

            for target_eid, old_tension in rivals.items():
                if old_tension <= 0:
                    continue

                new_tension = max(old_tension - decay, 0.0)
                if deterrence > 0:
                    new_tension = max(new_tension - deterrence, 0.0)
                if new_tension < grievance_floor:
                    new_tension = grievance_floor

                if new_tension != old_tension:
                    batched_updates.append(
                        (eid, target_eid, new_tension, deterrence > 0)
                    )
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid,
                        component="GraphStore", field="tension",
                        old_value=old_tension, new_value=new_tension,
                        domain=self.name,
                        trigger=(
                            "continuous:deterrence_decay" if deterrence > 0
                            else "continuous:tension_decay"
                        ),
                    ))

        # Apply all tension updates in ONE bulk query instead of N set_tension calls
        if batched_updates:
            graph.bulk_update_tensions(batched_updates)

        return changes

    def event_impact(self, event_type, source, target, world_state):
        """Phase 6: domain-specific impact enrichment for prediction matcher.
        Returns extra ImpactRules to APPEND to the static table."""
        from aisim.evolution.impact_table import ImpactRule

        extra: list[ImpactRule] = []
        if event_type == "sanction_imposed" and world_state is not None:
            is_oil = getattr(world_state, "is_oil_producer", None)
            if is_oil is not None and is_oil(target):
                extra.append(ImpactRule(
                    component="Energy", field="production",
                    direction=-1, strength=0.5, applies_to="target",
                ))
                extra.append(ImpactRule(
                    component="Economy", field="inflation",
                    direction=+1, strength=0.3, applies_to="target",
                ))
        return extra

    def check_thresholds(
        self,
        world: WorldState,
        current_time: float = 0.0,
        graph: "GraphStore | None" = None,
    ) -> list[SimEvent]:
        events: list[SimEvent] = []
        if graph is None:
            return events
        for eid, _ in world.get_entities_with(Economy):
            profile = world.get_component(eid, BehaviorProfile)
            if not profile:
                continue
            # Only auto-generate sanctions for aggressive nations
            if profile.aggression <= 0.6:
                continue
            tensions = graph.get_all_tensions(eid)
            for other_id, tension in tensions.items():
                # Very high tension + aggressive nation → sanction
                if tension > 0.9 and not graph.has_edge("SANCTIONS", eid, other_id):
                    if self._can_fire(eid, "sanction_imposed", current_time):
                        events.append(SimEvent(
                            time=0.0, priority=1, event_type="sanction_imposed",
                            source=eid, target=other_id,
                            payload={"severity": "moderate", "auto_generated": True},
                            caused_by=[],
                        ))
                        break  # one auto-sanction per entity per check
        return events
