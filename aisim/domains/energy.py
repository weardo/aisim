from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from aisim.components.economy import Economy
from aisim.components.energy import Energy
from aisim.components.military import Military
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore

logger = logging.getLogger(__name__)


class EnergyDomain:
    name = "energy"
    owns = [Energy]
    reads = [Economy, Military]
    event_types = {"oil_embargo", "energy_crisis", "renewable_transition"}
    heartbeat_interval = 7.0

    def __init__(self) -> None:
        self._warned_reserves: set[int] = set()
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

        if event.event_type == "oil_embargo":
            # Target's energy price rises, source reduces production by 10%
            if event.target is not None:
                target_energy = world.get_component(event.target, Energy)
                if target_energy is not None:
                    old_price = target_energy.energy_price_index
                    target_energy.energy_price_index = min(
                        target_energy.energy_price_index + 0.3, 10.0
                    )
                    changes.append(StateChange(
                        tick=event.time, entity_id=event.target, component="Energy",
                        field="energy_price_index", old_value=old_price,
                        new_value=target_energy.energy_price_index,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))

            source_energy = world.get_component(event.source, Energy)
            if source_energy is not None:
                old_prod = source_energy.oil_production
                source_energy.oil_production = max(
                    source_energy.oil_production * 0.90, 0.0
                )
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source, component="Energy",
                    field="oil_production", old_value=old_prod,
                    new_value=source_energy.oil_production,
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

        for eid, (energy,) in world.get_entities_with(Energy):
            # Check if entity has sanctions (energy exporters reduce production by 20%)
            # graph is a GraphCache per tick; is_sanctioned is O(1) after first call
            sanctioned = graph.is_sanctioned(eid)
            sanction_factor = 0.80 if sanctioned else 1.0

            # Oil reserves deplete based on production (production is barrels/day)
            if energy.oil_production > 0:
                old_reserves = energy.oil_reserves
                energy.oil_reserves = max(
                    energy.oil_reserves - energy.oil_production * sanction_factor * dt * 86400, 0.0
                )
                if energy.oil_reserves != old_reserves:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Energy",
                        field="oil_reserves", old_value=old_reserves, new_value=energy.oil_reserves,
                        domain=self.name, trigger="continuous:reserve_depletion",
                    ))

            # Renewable share grows slowly
            if energy.renewable_share < 1.0:
                old_renew = energy.renewable_share
                energy.renewable_share = min(energy.renewable_share + 0.00005 * dt, 1.0)
                if energy.renewable_share != old_renew:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Energy",
                        field="renewable_share", old_value=old_renew, new_value=energy.renewable_share,
                        domain=self.name, trigger="continuous:renewable_growth",
                    ))

            # Energy price adjusts based on independence
            # Low independence + sanctions → price rises
            if energy.energy_independence < 0.5 and sanctioned:
                old_price = energy.energy_price_index
                energy.energy_price_index = min(
                    energy.energy_price_index + 0.001 * (1.0 - energy.energy_independence) * dt,
                    10.0,
                )
                if energy.energy_price_index != old_price:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Energy",
                        field="energy_price_index", old_value=old_price,
                        new_value=energy.energy_price_index,
                        domain=self.name, trigger="continuous:price_pressure",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (energy,) in world.get_entities_with(Energy):
            # Energy crisis: price index too high
            if energy.energy_price_index > 3.0 and self._can_fire(eid, "energy_crisis", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="energy_crisis",
                    source=eid, target=None,
                    payload={"energy_price_index": energy.energy_price_index},
                    caused_by=[],
                ))

            # Low reserves warning: only for significant producers (>500k bpd)
            if energy.oil_production > 500000:
                years_remaining = energy.oil_reserves / (energy.oil_production * 365)
                if years_remaining < 10.0 and eid not in self._warned_reserves:
                    self._warned_reserves.add(eid)
                    logger.debug(
                        "Entity %d has only %.1f years of oil reserves remaining",
                        eid, years_remaining,
                    )

        return events
