from __future__ import annotations

from typing import TYPE_CHECKING

from aisim.components.military import Military
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.components.technology import Technology
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


class MilitaryDomain:
    name = "military"
    owns = [Military]
    reads = [Economy, BehaviorProfile, Technology]
    event_types = {"war_declared", "ceasefire", "military_buildup", "coup"}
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
        if event.event_type == "war_declared":
            return self._handle_war(event, world)
        if event.event_type == "military_buildup":
            return self._handle_buildup(event, world)
        if event.event_type == "ceasefire":
            return self._handle_ceasefire(event, world)
        if event.event_type == "coup":
            return self._handle_coup(event, world)
        return []

    def _handle_war(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        for eid in [event.source, event.target]:
            if eid is None:
                continue
            mil = world.get_component(eid, Military)
            if mil is None:
                continue
            old_conflicts = mil.active_conflicts
            mil.active_conflicts += 1
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Military",
                field="active_conflicts", old_value=old_conflicts,
                new_value=mil.active_conflicts, domain=self.name,
                trigger=f"event:{event.event_type}", caused_by=event.caused_by,
            ))
            old_readiness = mil.readiness
            mil.readiness = min(mil.readiness + 0.2, 1.0)
            if mil.readiness != old_readiness:
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Military",
                    field="readiness", old_value=old_readiness,
                    new_value=mil.readiness, domain=self.name,
                    trigger=f"event:{event.event_type}", caused_by=event.caused_by,
                ))
        return changes

    def _handle_buildup(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        eid = event.source
        mil = world.get_component(eid, Military)
        if mil is None:
            return changes
        old_readiness = mil.readiness
        mil.readiness = min(mil.readiness + 0.1, 1.0)
        if mil.readiness != old_readiness:
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Military",
                field="readiness", old_value=old_readiness,
                new_value=mil.readiness, domain=self.name,
                trigger=f"event:{event.event_type}",
            ))
        old_spending = mil.spending_gdp_ratio
        mil.spending_gdp_ratio = min(mil.spending_gdp_ratio + 0.005, 0.5)
        if mil.spending_gdp_ratio != old_spending:
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Military",
                field="spending_gdp_ratio", old_value=old_spending,
                new_value=mil.spending_gdp_ratio, domain=self.name,
                trigger=f"event:{event.event_type}",
            ))
        return changes

    def _handle_ceasefire(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        for eid in [event.source, event.target]:
            if eid is None:
                continue
            mil = world.get_component(eid, Military)
            if mil is None:
                continue
            old = mil.active_conflicts
            mil.active_conflicts = max(mil.active_conflicts - 1, 0)
            if mil.active_conflicts != old:
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Military",
                    field="active_conflicts", old_value=old,
                    new_value=mil.active_conflicts, domain=self.name,
                    trigger=f"event:{event.event_type}",
                ))
        return changes

    def _handle_coup(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        eid = event.source
        mil = world.get_component(eid, Military)
        if mil is not None:
            old_conflicts = mil.active_conflicts
            mil.active_conflicts += 1
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Military",
                field="active_conflicts", old_value=old_conflicts,
                new_value=mil.active_conflicts, domain=self.name,
                trigger=f"event:{event.event_type}", caused_by=event.caused_by,
            ))
            old_readiness = mil.readiness
            mil.readiness = min(mil.readiness + 0.2, 1.0)
            if mil.readiness != old_readiness:
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Military",
                    field="readiness", old_value=old_readiness,
                    new_value=mil.readiness, domain=self.name,
                    trigger=f"event:{event.event_type}", caused_by=event.caused_by,
                ))
        return changes

    def update_continuous(
        self,
        world: WorldState,
        dt: float,
        graph: "GraphStore",
    ) -> list[StateChange]:
        changes: list[StateChange] = []
        for eid, (mil,) in world.get_entities_with(Military):
            # Readiness decay when peaceful
            if mil.active_conflicts == 0 and mil.readiness > 0.3:
                old = mil.readiness
                mil.readiness = max(mil.readiness - 0.001 * dt, 0.3)
                if mil.readiness != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Military",
                        field="readiness", old_value=old, new_value=mil.readiness,
                        domain=self.name, trigger="continuous:readiness_decay",
                    ))

            # Attrition during conflict
            if mil.active_conflicts > 0:
                old = mil.strength
                mil.strength = max(mil.strength - 0.0005 * mil.active_conflicts * dt, 0.0)
                if mil.strength != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Military",
                        field="strength", old_value=old, new_value=mil.strength,
                        domain=self.name, trigger="continuous:war_attrition",
                    ))

            # Tech innovation boosts military strength
            tech = world.get_component(eid, Technology)
            if tech is not None:
                old = mil.strength
                mil.strength = min(mil.strength + world.coefficients.tech_military_boost * tech.innovation_index * dt, 1.0)
                if mil.strength != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Military",
                        field="strength", old_value=old, new_value=mil.strength,
                        domain=self.name, trigger="continuous:tech_boosts_strength",
                    ))

        return changes

    def check_thresholds(
        self,
        world: WorldState,
        current_time: float = 0.0,
        graph: "GraphStore | None" = None,
    ) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (mil,) in world.get_entities_with(Military):
            # Military crisis: low readiness during conflict
            if mil.readiness < 0.3 and mil.active_conflicts > 0:
                if self._can_fire(eid, "military_crisis", current_time):
                    events.append(SimEvent(
                        time=0.0, priority=1, event_type="military_crisis",
                        source=eid, target=None,
                        payload={"readiness": mil.readiness, "conflicts": mil.active_conflicts},
                        caused_by=[],
                    ))

            # Automatic buildup when tensions are very high
            profile = world.get_component(eid, BehaviorProfile)
            if graph is not None and profile and profile.aggression > 0.6 and mil.readiness > 0.5:
                tensions = graph.get_all_tensions(eid)
                for other_id, tension in tensions.items():
                    if tension > 0.85:
                        if self._can_fire(eid, "military_buildup", current_time):
                            events.append(SimEvent(
                                time=0.0, priority=1, event_type="military_buildup",
                                source=eid, target=None,
                                payload={"trigger_tension": tension, "rival": other_id},
                                caused_by=[],
                            ))
                        break  # one buildup per entity per check
        return events
