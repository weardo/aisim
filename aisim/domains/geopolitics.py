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
        if graph is None:
            return []
        if event.event_type == "sanction_imposed":
            return self._handle_sanction(event, world, graph)
        if event.event_type in ("protest", "social_crisis"):
            return self._handle_internal_instability(event, world, graph)
        if event.event_type == "military_crisis":
            return self._handle_military_crisis(event, world)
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
        graph.set_tension(target, source, new_tension, tick=event.time)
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
            graph.set_tension(rival, source, new_tension, tick=event.time)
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
                graph.set_tension(source, other_id, new_tension, tick=event.time)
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
        # Iterate nations via Economy component (every nation has one)
        for eid, _ in world.get_entities_with(Economy):
            # Read current RIVALS edges for this entity
            rivals_edges = graph.get_edges_from(eid, "RIVALS")
            if not rivals_edges:
                # Still check historical grievance / deterrence — but with no edges
                # there is nothing to decay
                continue

            # Historical grievance floor
            hist = world.get_component(eid, HistoricalContext)
            total_grievance = 0.0
            if hist is not None:
                total_grievance = sum(hist.grievances.values())
            grievance_floor = total_grievance * 0.05

            # Military deterrence
            mil = world.get_component(eid, Military)
            deterrence = 0.0
            if mil is not None and mil.strength > 0.5:
                deterrence = mil.strength * world.coefficients.deterrence_decay_bonus * dt

            decay = _TENSION_DECAY_RATE * dt

            for edge in rivals_edges:
                target_eid = edge["target_eid"]
                old_tension = float(edge["tension"])
                if edge.get("immutable") is True:
                    # Immutable edges — never decay, never change
                    continue
                if old_tension <= 0:
                    continue

                new_tension = max(old_tension - decay, 0.0)

                # Deterrence decay bonus
                if deterrence > 0:
                    new_tension = max(new_tension - deterrence, 0.0)

                # Historical grievance floor (can't decay below this)
                if new_tension < grievance_floor:
                    new_tension = grievance_floor

                if new_tension != old_tension:
                    graph.set_tension(eid, target_eid, new_tension)
                    trigger = (
                        "continuous:deterrence_decay" if deterrence > 0
                        else "continuous:tension_decay"
                    )
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid,
                        component="GraphStore", field="tension",
                        old_value=old_tension, new_value=new_tension,
                        domain=self.name, trigger=trigger,
                    ))

        return changes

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
