from __future__ import annotations

from typing import TYPE_CHECKING

from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.technology import Technology
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


class TechnologyDomain:
    name = "technology"
    owns = [Technology]
    reads = [Economy, Military]
    event_types = {"tech_breakthrough", "tech_sanctions"}
    heartbeat_interval = 30.0

    def __init__(self) -> None:
        self._initial_innovation: dict[int, float] = {}

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []

        if event.event_type == "tech_breakthrough":
            tech = world.get_component(event.source, Technology)
            if tech is not None:
                old = tech.innovation_index
                tech.innovation_index = min(tech.innovation_index + 0.05, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source, component="Technology",
                    field="innovation_index", old_value=old, new_value=tech.innovation_index,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        elif event.event_type == "tech_sanctions":
            if event.target is not None:
                tech = world.get_component(event.target, Technology)
                if tech is not None:
                    old = tech.digital_infrastructure
                    tech.digital_infrastructure = max(tech.digital_infrastructure - 0.05, 0.0)
                    changes.append(StateChange(
                        tick=event.time, entity_id=event.target, component="Technology",
                        field="digital_infrastructure", old_value=old,
                        new_value=tech.digital_infrastructure,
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

        for eid, (tech,) in world.get_entities_with(Technology):
            # Track initial innovation for crisis detection
            if eid not in self._initial_innovation:
                self._initial_innovation[eid] = tech.innovation_index

            # Check if entity has sanctions (reduces innovation growth by 50%)
            # graph is a GraphCache per tick; is_sanctioned is O(1) after first call
            sanction_factor = 0.5 if graph.is_sanctioned(eid) else 1.0

            # Innovation grows based on R&D spending (monthly rate)
            old_innov = tech.innovation_index
            tech.innovation_index += tech.rd_spending_gdp * 0.01 * dt / 30.0 * sanction_factor
            if tech.innovation_index != old_innov:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Technology",
                    field="innovation_index", old_value=old_innov, new_value=tech.innovation_index,
                    domain=self.name, trigger="continuous:rd_investment",
                ))

            # Digital infrastructure improves for nations below 0.9 (diminishing returns)
            if tech.digital_infrastructure < 0.9:
                old_infra = tech.digital_infrastructure
                tech.digital_infrastructure += 0.0002 * dt
                if tech.digital_infrastructure != old_infra:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Technology",
                        field="digital_infrastructure", old_value=old_infra,
                        new_value=tech.digital_infrastructure,
                        domain=self.name, trigger="continuous:digital_growth",
                    ))

            # Tech workforce grows with innovation
            old_workforce = tech.tech_workforce_ratio
            tech.tech_workforce_ratio += tech.innovation_index * 0.00005 * dt
            if tech.tech_workforce_ratio != old_workforce:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Technology",
                    field="tech_workforce_ratio", old_value=old_workforce,
                    new_value=tech.tech_workforce_ratio,
                    domain=self.name, trigger="continuous:workforce_growth",
                ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (tech,) in world.get_entities_with(Technology):
            initial = self._initial_innovation.get(eid)
            if initial is not None and initial >= 0.5 and tech.innovation_index < 0.2:
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="tech_decline",
                    source=eid, target=None,
                    payload={"innovation_index": tech.innovation_index, "initial": initial},
                    caused_by=[],
                ))
        return events
