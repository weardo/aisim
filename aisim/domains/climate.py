from __future__ import annotations

from aisim.components.climate import Climate
from aisim.components.economy import Economy
from aisim.components.energy import Energy
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph


class ClimateDomain:
    name = "climate"
    owns = [Climate]
    reads = [Economy, Energy]
    event_types = {"natural_disaster", "climate_agreement"}
    heartbeat_interval = 90.0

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
        changes: list[StateChange] = []

        if event.event_type == "natural_disaster":
            # Record disaster risk spike for the affected entity
            if event.target is not None:
                climate = world.get_component(event.target, Climate)
                if climate is not None:
                    old_risk = climate.disaster_risk
                    climate.disaster_risk = min(climate.disaster_risk + 0.1, 1.0)
                    changes.append(StateChange(
                        tick=event.time, entity_id=event.target, component="Climate",
                        field="disaster_risk", old_value=old_risk, new_value=climate.disaster_risk,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))

        elif event.event_type == "climate_agreement":
            # Boost green policy score for the source entity
            climate = world.get_component(event.source, Climate)
            if climate is not None:
                old_score = climate.green_policy_score
                climate.green_policy_score = min(climate.green_policy_score + 0.1, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source, component="Climate",
                    field="green_policy_score", old_value=old_score,
                    new_value=climate.green_policy_score,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (climate,) in world.get_entities_with(Climate):
            # Emissions grow with GDP growth
            econ = world.get_component(eid, Economy)
            if econ is not None:
                # Use a modest baseline GDP growth rate of 2% annually
                gdp_growth_rate = 0.02
                old_emissions = climate.co2_emissions
                climate.co2_emissions = max(
                    climate.co2_emissions + (gdp_growth_rate * climate.co2_emissions * 0.5) * dt / 90.0,
                    0.0,
                )
                if climate.co2_emissions != old_emissions:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Climate",
                        field="co2_emissions", old_value=old_emissions, new_value=climate.co2_emissions,
                        domain=self.name, trigger="continuous:gdp_driven_emissions",
                    ))

            # Emissions reduced by green policy
            if climate.green_policy_score > 0:
                old_emissions = climate.co2_emissions
                climate.co2_emissions = max(
                    climate.co2_emissions - climate.green_policy_score * climate.co2_emissions * 0.001 * dt / 90.0,
                    0.0,
                )
                if climate.co2_emissions != old_emissions:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Climate",
                        field="co2_emissions", old_value=old_emissions, new_value=climate.co2_emissions,
                        domain=self.name, trigger="continuous:green_policy_reduction",
                    ))

            # Renewable share reduces emissions
            energy = world.get_component(eid, Energy)
            if energy is not None:
                old_emissions = climate.co2_emissions
                # Higher renewable share = lower emission growth
                climate.co2_emissions = max(
                    climate.co2_emissions * (1 - world.coefficients.renewable_emission_reduction * energy.renewable_share * dt / 90.0),
                    0.0,
                )
                if climate.co2_emissions != old_emissions:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Climate",
                        field="co2_emissions", old_value=old_emissions, new_value=climate.co2_emissions,
                        domain=self.name, trigger="continuous:renewable_reduces_emissions",
                    ))

            # Disaster risk increases slowly with temperature anomaly
            if climate.disaster_risk < 1.0:
                old_risk = climate.disaster_risk
                climate.disaster_risk = min(
                    climate.disaster_risk + climate.temperature_anomaly * 0.0001 * dt / 90.0,
                    1.0,
                )
                if climate.disaster_risk != old_risk:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Climate",
                        field="disaster_risk", old_value=old_risk, new_value=climate.disaster_risk,
                        domain=self.name, trigger="continuous:temperature_risk",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (climate,) in world.get_entities_with(Climate):
            if climate.disaster_risk > 0.7 and self._can_fire(eid, "natural_disaster", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="natural_disaster",
                    source=eid, target=eid,
                    payload={"disaster_risk": climate.disaster_risk},
                    caused_by=[],
                ))
        return events
