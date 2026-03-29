from __future__ import annotations

from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph

_TENSION_INCREASE = {"light": 0.05, "moderate": 0.15, "heavy": 0.3}
_TENSION_DECAY_RATE = 0.02  # per day


class GeopoliticsDomain:
    name = "geopolitics"
    owns = [Diplomacy]
    reads = [Economy, BehaviorProfile, Military]
    event_types = {"sanction_imposed", "war_declared", "treaty_signed"}
    heartbeat_interval = 7.0

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world)
        return []

    def _handle_sanction(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        source, target = event.source, event.target
        severity = event.payload.get("severity", "moderate")
        tension_delta = _TENSION_INCREASE.get(severity, 0.15)

        target_diplo = world.get_component(target, Diplomacy)
        if target_diplo is not None:
            old_tension = target_diplo.diplomatic_tension.get(source, 0.0)
            new_tension = min(old_tension + tension_delta, 1.0)
            target_diplo.diplomatic_tension[source] = new_tension
            changes.append(StateChange(
                tick=event.time, entity_id=target,
                component="Diplomacy", field="diplomatic_tension",
                old_value=old_tension, new_value=new_tension,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            if source not in target_diplo.sanctions_received:
                target_diplo.sanctions_received.append(source)

        source_diplo = world.get_component(source, Diplomacy)
        if source_diplo is not None:
            if target not in source_diplo.sanctions_imposed:
                source_diplo.sanctions_imposed.append(target)

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []
        for eid, (diplo,) in world.get_entities_with(Diplomacy):
            for other_id in list(diplo.diplomatic_tension.keys()):
                old_tension = diplo.diplomatic_tension[other_id]
                if old_tension <= 0:
                    continue
                decay = _TENSION_DECAY_RATE * dt
                new_tension = max(old_tension - decay, 0.0)
                diplo.diplomatic_tension[other_id] = new_tension
                if new_tension != old_tension:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid,
                        component="Diplomacy", field="diplomatic_tension",
                        old_value=old_tension, new_value=new_tension,
                        domain=self.name, trigger="continuous:tension_decay",
                    ))

            # Military strength provides deterrence (faster tension decay)
            mil = world.get_component(eid, Military)
            if mil is not None and mil.strength > 0.5:
                # Strong nations' tensions decay faster
                for other_id in list(diplo.diplomatic_tension.keys()):
                    old_tension = diplo.diplomatic_tension[other_id]
                    bonus_decay = mil.strength * 0.005 * dt
                    diplo.diplomatic_tension[other_id] = max(
                        diplo.diplomatic_tension[other_id] - bonus_decay, 0.0
                    )
                    new_tension = diplo.diplomatic_tension[other_id]
                    if new_tension != old_tension:
                        changes.append(StateChange(
                            tick=0.0, entity_id=eid,
                            component="Diplomacy", field="diplomatic_tension",
                            old_value=old_tension, new_value=new_tension,
                            domain=self.name, trigger="continuous:deterrence_decay",
                        ))

        return changes

    def check_thresholds(self, world: WorldState) -> list[SimEvent]:
        return []
