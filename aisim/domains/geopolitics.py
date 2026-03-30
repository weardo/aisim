from __future__ import annotations

from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.history import HistoricalContext
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph

_TENSION_INCREASE = {"light": 0.05, "moderate": 0.15, "heavy": 0.3}
_TENSION_DECAY_RATE = 0.02  # per day


class GeopoliticsDomain:
    name = "geopolitics"
    owns = [Diplomacy]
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

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world)
        if event.event_type in ("protest", "social_crisis"):
            return self._handle_internal_instability(event, world)
        if event.event_type == "military_crisis":
            return self._handle_military_crisis(event, world)
        if event.event_type in ("coup", "regime_change"):
            return self._handle_political_upheaval(event, world)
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

    def _handle_internal_instability(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        # Rivals see opportunity — tension rises with rivals
        diplo = world.get_component(event.source, Diplomacy)
        if diplo is not None:
            for rival in diplo.rivals:
                rival_diplo = world.get_component(rival, Diplomacy)
                if rival_diplo is not None:
                    old = rival_diplo.diplomatic_tension.get(event.source, 0.0)
                    rival_diplo.diplomatic_tension[event.source] = min(old + 0.05, 1.0)
                    changes.append(StateChange(
                        tick=event.time, entity_id=rival,
                        component="Diplomacy", field="diplomatic_tension",
                        old_value=old, new_value=rival_diplo.diplomatic_tension[event.source],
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

    def _handle_political_upheaval(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        diplo = world.get_component(event.source, Diplomacy)
        if diplo is not None:
            for other_id in list(diplo.diplomatic_tension.keys()):
                old = diplo.diplomatic_tension[other_id]
                diplo.diplomatic_tension[other_id] = min(old + 0.2, 1.0)
                if diplo.diplomatic_tension[other_id] != old:
                    changes.append(StateChange(
                        tick=event.time, entity_id=event.source,
                        component="Diplomacy", field="diplomatic_tension",
                        old_value=old, new_value=diplo.diplomatic_tension[other_id],
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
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

            # Historical grievances increase baseline tension
            hist = world.get_component(eid, HistoricalContext)
            if hist:
                total_grievance = sum(hist.grievances.values())
                if total_grievance > 0:
                    # Grievances contribute a small constant tension pressure
                    for other_id in list(diplo.diplomatic_tension.keys()):
                        min_tension = total_grievance * 0.05  # grievance prevents full decay
                        if diplo.diplomatic_tension[other_id] < min_tension:
                            diplo.diplomatic_tension[other_id] = min_tension

            # Military strength provides deterrence (faster tension decay)
            mil = world.get_component(eid, Military)
            if mil is not None and mil.strength > 0.5:
                # Strong nations' tensions decay faster
                for other_id in list(diplo.diplomatic_tension.keys()):
                    old_tension = diplo.diplomatic_tension[other_id]
                    bonus_decay = mil.strength * world.coefficients.deterrence_decay_bonus * dt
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

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (diplo,) in world.get_entities_with(Diplomacy):
            profile = world.get_component(eid, BehaviorProfile)
            if not profile:
                continue
            for other_id, tension in diplo.diplomatic_tension.items():
                # Very high tension + aggressive nation → sanction
                if tension > 0.9 and profile.aggression > 0.6:
                    if other_id not in diplo.sanctions_imposed:
                        if self._can_fire(eid, "sanction_imposed", current_time):
                            events.append(SimEvent(
                                time=0.0, priority=1, event_type="sanction_imposed",
                                source=eid, target=other_id,
                                payload={"severity": "moderate", "auto_generated": True},
                                caused_by=[],
                            ))
                            break  # one auto-sanction per entity per check
        return events
