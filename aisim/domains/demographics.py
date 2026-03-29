from __future__ import annotations

from aisim.components.demographics import Demographics
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph


class DemographicsDomain:
    name = "demographics"
    owns = [Demographics]
    reads = [Economy, Military]
    event_types = {"pandemic", "migration_wave", "natural_disaster"}
    heartbeat_interval = 30.0

    def __init__(self) -> None:
        # Track initial populations for crisis threshold detection
        self._initial_population: dict[int, float] = {}
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid: int, event_type: str, current_time: float, cooldown: float = 30.0) -> bool:
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "migration_wave":
            return self._handle_migration(event, world)
        if event.event_type == "natural_disaster":
            return self._handle_natural_disaster(event, world)
        return []

    def _handle_natural_disaster(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        demo = world.get_component(event.source, Demographics)
        if demo is not None:
            old = demo.population
            demo.population -= demo.population * 0.001  # 0.1% casualty
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Demographics",
                field="population", old_value=old, new_value=demo.population,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
        return changes

    def _handle_migration(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        migrants = float(event.payload.get("migrants", 0))
        if migrants <= 0:
            return changes

        # Target gains population, source loses it
        if event.target is not None:
            target_demo = world.get_component(event.target, Demographics)
            if target_demo is not None:
                old = target_demo.population
                target_demo.population += migrants
                changes.append(StateChange(
                    tick=event.time, entity_id=event.target, component="Demographics",
                    field="population", old_value=old, new_value=target_demo.population,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        source_demo = world.get_component(event.source, Demographics)
        if source_demo is not None:
            old = source_demo.population
            source_demo.population = max(source_demo.population - migrants, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Demographics",
                field="population", old_value=old, new_value=source_demo.population,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (demo,) in world.get_entities_with(Demographics):
            # Seed initial population for crisis tracking
            if eid not in self._initial_population:
                self._initial_population[eid] = demo.population

            # Population growth/shrinkage
            old_pop = demo.population
            demo.population += demo.population * (demo.growth_rate / 365.0) * dt

            # War causes additional population loss
            # Rate: ~0.05% annual loss per conflict (0.000005/day * 365 ≈ 0.18% with dampening)
            mil = world.get_component(eid, Military)
            if mil is not None and mil.active_conflicts > 0:
                demo.population -= demo.population * 0.000005 * dt * mil.active_conflicts

            if demo.population != old_pop:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Demographics",
                    field="population", old_value=old_pop, new_value=demo.population,
                    domain=self.name, trigger="continuous:population_dynamics",
                ))

            # Urbanization creep for developing nations
            if demo.urbanization < 0.8:
                old_urb = demo.urbanization
                demo.urbanization = min(demo.urbanization + 0.0001 * dt, 1.0)
                if demo.urbanization != old_urb:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Demographics",
                        field="urbanization", old_value=old_urb, new_value=demo.urbanization,
                        domain=self.name, trigger="continuous:urbanization_creep",
                    ))

            # Median age increases for aging populations
            if demo.growth_rate < 0:
                old_age = demo.median_age
                demo.median_age += 0.003 * dt
                if demo.median_age != old_age:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Demographics",
                        field="median_age", old_value=old_age, new_value=demo.median_age,
                        domain=self.name, trigger="continuous:aging",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (demo,) in world.get_entities_with(Demographics):
            initial = self._initial_population.get(eid)
            if initial is not None and demo.population < 0.5 * initial:
                if self._can_fire(eid, "demographic_crisis", current_time):
                    events.append(SimEvent(
                        time=0.0, priority=1, event_type="demographic_crisis",
                        source=eid, target=None,
                        payload={"population": demo.population, "initial": initial},
                        caused_by=[],
                    ))
        return events
