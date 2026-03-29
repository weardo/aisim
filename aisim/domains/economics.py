from __future__ import annotations

from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph, TRANSFER_FUNCTIONS

_SANCTION_SEVERITY = {
    "light": 0.8,
    "moderate": 0.5,
    "heavy": 0.2,
}

_BASE_GROWTH_RATE = 0.02  # 2% per year


class EconomicsDomain:
    name = "economics"
    owns = [Economy, TradeRelationship]
    reads: list[type] = []
    event_types = {"sanction_imposed", "trade_deal_signed", "resource_shock"}
    heartbeat_interval = 1.0

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world)
        return []

    def _handle_sanction(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []
        severity = event.payload.get("severity", "moderate")
        multiplier = _SANCTION_SEVERITY.get(severity, 0.5)
        source = event.source
        target = event.target

        for eid, (tr,) in world.get_entities_with(TradeRelationship):
            if source in tr.parties and target in tr.parties:
                old_volume = tr.volume
                tr.volume = old_volume * multiplier
                changes.append(StateChange(
                    tick=event.time, entity_id=eid,
                    component="TradeRelationship", field="volume",
                    old_value=old_volume, new_value=tr.volume,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

                # Sanctions also reduce trade_balance for the target entity
                lost_volume = old_volume - tr.volume
                target_econ = world.get_component(target, Economy)
                if target_econ is not None:
                    old_balance = target_econ.trade_balance
                    target_econ.trade_balance -= lost_volume
                    changes.append(StateChange(
                        tick=event.time, entity_id=target,
                        component="Economy", field="trade_balance",
                        old_value=old_balance, new_value=target_econ.trade_balance,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []
        daily_growth = _BASE_GROWTH_RATE / 365.0

        for eid, (econ,) in world.get_entities_with(Economy):
            old_gdp = econ.gdp
            growth = daily_growth * econ.gdp * dt

            # Trade dependency effects — normalized by upstream GDP
            for dep in graph.get_upstream(eid):
                upstream_id = dep["upstream"]
                upstream_econ = world.get_component(upstream_id, Economy)
                if upstream_econ is None or upstream_econ.gdp == 0:
                    continue
                tf_name = dep["transfer_function"]
                tf = TRANSFER_FUNCTIONS.get(tf_name)
                if tf is None:
                    continue
                normalized_balance = upstream_econ.trade_balance / upstream_econ.gdp
                trade_effect = tf(normalized_balance, dep["weight"], dt)
                growth += trade_effect * econ.gdp

            econ.gdp = old_gdp + growth

            if econ.gdp != old_gdp:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid,
                    component="Economy", field="gdp",
                    old_value=old_gdp, new_value=econ.gdp,
                    domain=self.name, trigger="ode:gdp_growth",
                    caused_by=[],
                ))

        return changes

    def check_thresholds(self, world: WorldState) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (econ,) in world.get_entities_with(Economy):
            if econ.gdp < 0 or econ.unemployment > 0.25:
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="economic_crisis",
                    source=eid, target=None,
                    payload={"gdp": econ.gdp, "unemployment": econ.unemployment},
                    caused_by=[],
                ))
        return events
