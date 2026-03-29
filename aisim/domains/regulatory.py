from __future__ import annotations

from aisim.components.regulatory import Regulatory
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph

try:
    from aisim.components.economy import Economy
except ImportError:
    Economy = None  # type: ignore[assignment,misc]

try:
    from aisim.components.social import Social
except ImportError:
    Social = None  # type: ignore[assignment,misc]


class RegulatoryDomain:
    name = "regulatory"
    owns = [Regulatory]
    reads = [Economy, Social] if (Economy is not None and Social is not None) else []
    event_types = {"regulation_passed", "deregulation", "trade_policy_change"}
    heartbeat_interval = 30.0

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]:
        changes: list[StateChange] = []

        reg = world.get_component(event.source, Regulatory)
        if reg is None:
            return changes

        if event.event_type == "regulation_passed":
            old_rq = reg.regulatory_quality
            old_bf = reg.business_freedom
            reg.regulatory_quality = min(reg.regulatory_quality + 0.03, 1.0)
            reg.business_freedom = max(reg.business_freedom - 0.02, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Regulatory",
                field="regulatory_quality", old_value=old_rq, new_value=reg.regulatory_quality,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Regulatory",
                field="business_freedom", old_value=old_bf, new_value=reg.business_freedom,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "deregulation":
            old_bf = reg.business_freedom
            old_rq = reg.regulatory_quality
            reg.business_freedom = min(reg.business_freedom + 0.05, 1.0)
            reg.regulatory_quality = max(reg.regulatory_quality - 0.02, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Regulatory",
                field="business_freedom", old_value=old_bf, new_value=reg.business_freedom,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Regulatory",
                field="regulatory_quality", old_value=old_rq, new_value=reg.regulatory_quality,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "trade_policy_change":
            old_to = reg.trade_openness
            amount = event.payload.get("amount", 0.0)
            reg.trade_openness = max(0.0, min(1.0, reg.trade_openness + amount))
            changes.append(StateChange(
                tick=event.time, entity_id=event.source, component="Regulatory",
                field="trade_openness", old_value=old_to, new_value=reg.trade_openness,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (reg,) in world.get_entities_with(Regulatory):
            # Corruption slowly worsens without oversight
            old_ci = reg.corruption_index
            reg.corruption_index -= 0.00005 * dt
            # High regulatory quality counteracts corruption
            reg.corruption_index += reg.regulatory_quality * 0.00003 * dt
            reg.corruption_index = max(0.0, min(1.0, reg.corruption_index))
            if reg.corruption_index != old_ci:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Regulatory",
                    field="corruption_index", old_value=old_ci, new_value=reg.corruption_index,
                    domain=self.name, trigger="continuous:corruption_dynamics",
                ))

            # Trade openness slowly adjusts toward global mean (0.65)
            old_to = reg.trade_openness
            reg.trade_openness += (0.65 - reg.trade_openness) * 0.0001 * dt
            reg.trade_openness = max(0.0, min(1.0, reg.trade_openness))
            if reg.trade_openness != old_to:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Regulatory",
                    field="trade_openness", old_value=old_to, new_value=reg.trade_openness,
                    domain=self.name, trigger="continuous:trade_convergence",
                ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (reg,) in world.get_entities_with(Regulatory):
            if reg.corruption_index < 0.2:
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="corruption_crisis",
                    source=eid, target=None,
                    payload={"corruption_index": reg.corruption_index},
                    caused_by=[],
                ))
        return events
