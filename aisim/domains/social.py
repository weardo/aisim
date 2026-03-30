from __future__ import annotations

from aisim.components.social import Social
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.demographics import Demographics
from aisim.components.media import Media
from aisim.components.finance import Finance
from aisim.components.behavior import BehaviorProfile
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph


class SocialDomain:
    name = "social"
    owns = [Social]
    reads = [Economy, Military, Demographics, Media, Finance]
    event_types = {
        "protest", "social_reform", "crackdown",
        "economic_crisis", "currency_crisis", "energy_crisis",
        "corruption_crisis", "pandemic", "coup", "regime_change", "social_media_trend",
    }
    heartbeat_interval = 14.0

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
        eid = event.source

        if event.event_type == "pandemic":
            source = event.source
            for pid, (s,) in world.get_entities_with(Social):
                old_unrest = s.unrest_level
                old_trust = s.public_trust
                if pid == source:
                    s.unrest_level = min(s.unrest_level + 0.15, 1.0)  # full impact to source
                    s.public_trust = max(s.public_trust - 0.10, 0.0)
                else:
                    s.unrest_level = min(s.unrest_level + 0.05, 1.0)  # ripple to others
                    s.public_trust = max(s.public_trust - 0.03, 0.0)
                if s.unrest_level != old_unrest:
                    changes.append(StateChange(
                        tick=event.time, entity_id=pid, component="Social",
                        field="unrest_level", old_value=old_unrest, new_value=s.unrest_level,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
                if s.public_trust != old_trust:
                    changes.append(StateChange(
                        tick=event.time, entity_id=pid, component="Social",
                        field="public_trust", old_value=old_trust, new_value=s.public_trust,
                        domain=self.name, trigger=f"event:{event.event_type}",
                        caused_by=event.caused_by,
                    ))
            return changes

        social = world.get_component(eid, Social)
        if social is None:
            return changes

        if event.event_type == "protest":
            old_unrest = social.unrest_level
            old_trust = social.public_trust
            social.unrest_level = min(social.unrest_level + 0.1, 1.0)
            social.public_trust = max(social.public_trust - 0.05, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "crackdown":
            old_unrest = social.unrest_level
            old_trust = social.public_trust
            social.unrest_level = max(social.unrest_level - 0.15, 0.0)
            social.public_trust = max(social.public_trust - 0.10, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "social_reform":
            old_gini = social.inequality_gini
            old_trust = social.public_trust
            social.inequality_gini = max(social.inequality_gini - 0.02, 0.0)
            social.public_trust = min(social.public_trust + 0.05, 1.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="inequality_gini", old_value=old_gini, new_value=social.inequality_gini,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "economic_crisis":
            old_unrest = social.unrest_level
            old_trust = social.public_trust
            social.unrest_level = min(social.unrest_level + 0.2, 1.0)
            social.public_trust = max(social.public_trust - 0.15, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "currency_crisis":
            old_unrest = social.unrest_level
            old_trust = social.public_trust
            social.unrest_level = min(social.unrest_level + 0.15, 1.0)
            social.public_trust = max(social.public_trust - 0.10, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "energy_crisis":
            old_unrest = social.unrest_level
            social.unrest_level = min(social.unrest_level + 0.10, 1.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "corruption_crisis":
            old_trust = social.public_trust
            old_unrest = social.unrest_level
            social.public_trust = max(social.public_trust - 0.15, 0.0)
            social.unrest_level = min(social.unrest_level + 0.10, 1.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "coup":
            old_stab = social.stability_index
            old_unrest = social.unrest_level
            old_trust = social.public_trust
            social.stability_index = max(social.stability_index - 0.4, 0.0)
            social.unrest_level = min(social.unrest_level + 0.3, 1.0)
            social.public_trust = max(social.public_trust - 0.3, 0.0)
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="stability_index", old_value=old_stab, new_value=social.stability_index,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "regime_change":
            old_stab = social.stability_index
            old_trust = social.public_trust
            social.stability_index = max(social.stability_index - 0.2, 0.0)
            social.public_trust = 0.3
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="stability_index", old_value=old_stab, new_value=social.stability_index,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="public_trust", old_value=old_trust, new_value=social.public_trust,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        elif event.event_type == "social_media_trend":
            effects = event.payload.get("effect", {})
            intensity = event.payload.get("intensity", 0.5)
            old_unrest = social.unrest_level
            social.unrest_level = min(
                social.unrest_level + effects.get("unrest", intensity * 0.05), 1.0
            )
            changes.append(StateChange(
                tick=event.time, entity_id=eid, component="Social",
                field="unrest_level", old_value=old_unrest, new_value=social.unrest_level,
                domain=self.name, trigger=f"event:{event.event_type}",
                caused_by=event.caused_by,
            ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (social,) in world.get_entities_with(Social):
            econ = world.get_component(eid, Economy)
            mil = world.get_component(eid, Military)

            # Unrest increases with high unemployment (>5%) — Alesina-Perotti
            if econ is not None and econ.unemployment > 0.05:
                old = social.unrest_level
                social.unrest_level = min(
                    social.unrest_level + (econ.unemployment - 0.05) * world.coefficients.unemployment_unrest * dt / 365.0, 1.0
                )
                if social.unrest_level != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="unrest_level", old_value=old, new_value=social.unrest_level,
                        domain=self.name, trigger="continuous:unemployment_unrest",
                    ))

            # High inflation → unrest
            if econ is not None and econ.inflation > 0.10:
                old = social.unrest_level
                social.unrest_level = min(
                    social.unrest_level + (econ.inflation - 0.10) * world.coefficients.inflation_unrest * dt / 365.0, 1.0
                )
                if social.unrest_level != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="unrest_level", old_value=old, new_value=social.unrest_level,
                        domain=self.name, trigger="continuous:inflation_unrest",
                    ))

            # Unrest increases with high inequality (gini > 0.35)
            if social.inequality_gini > 0.35:
                old = social.unrest_level
                social.unrest_level = min(
                    social.unrest_level + (social.inequality_gini - 0.35) * 0.0005 * dt, 1.0
                )
                if social.unrest_level != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="unrest_level", old_value=old, new_value=social.unrest_level,
                        domain=self.name, trigger="continuous:inequality_unrest",
                    ))

            # Unrest increases during war
            if mil is not None and mil.active_conflicts > 0:
                old = social.unrest_level
                social.unrest_level = min(social.unrest_level + 0.0003 * dt, 1.0)
                if social.unrest_level != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="unrest_level", old_value=old, new_value=social.unrest_level,
                        domain=self.name, trigger="continuous:war_unrest",
                    ))

            # Stability erodes with unrest (only when unrest is high); floor at 0.05
            old = social.stability_index
            social.stability_index = max(
                social.stability_index - max(social.unrest_level - 0.1, 0.0) * 0.001 * dt, 0.05
            )
            if social.stability_index != old:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Social",
                    field="stability_index", old_value=old, new_value=social.stability_index,
                    domain=self.name, trigger="continuous:unrest_erodes_stability",
                ))

            # Public trust decays with high inflation (>5%)
            if econ is not None and econ.inflation > 0.05:
                old = social.public_trust
                social.public_trust = max(
                    social.public_trust - (econ.inflation - 0.05) * 0.05 * dt / 365.0, 0.0
                )
                if social.public_trust != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="public_trust", old_value=old, new_value=social.public_trust,
                        domain=self.name, trigger="continuous:inflation_erodes_trust",
                    ))

            # Natural unrest decay toward equilibrium
            old = social.unrest_level
            social.unrest_level = max(social.unrest_level - 0.005 * dt / 14.0, 0.0)
            if social.unrest_level != old:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Social",
                    field="unrest_level", old_value=old, new_value=social.unrest_level,
                    domain=self.name, trigger="continuous:unrest_natural_decay",
                ))

            # Stability recovery when unrest is low
            if social.unrest_level < 0.2 and social.stability_index < 0.8:
                old = social.stability_index
                social.stability_index = min(social.stability_index + 0.001 * dt / 14.0, 0.8)
                if social.stability_index != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="stability_index", old_value=old, new_value=social.stability_index,
                        domain=self.name, trigger="continuous:stability_recovery",
                    ))

            # Media disinformation → trust erosion
            media = world.get_component(eid, Media)
            if media is not None:
                old = social.public_trust
                social.public_trust = max(
                    social.public_trust - media.disinformation_level * world.coefficients.disinformation_trust * dt, 0.0
                )
                if social.public_trust != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="public_trust", old_value=old, new_value=social.public_trust,
                        domain=self.name, trigger="continuous:disinformation_erodes_trust",
                    ))

            # Stock market → trust (wealth effect)
            finance = world.get_component(eid, Finance)
            if finance is not None:
                old = social.public_trust
                social.public_trust = min(
                    max(
                        social.public_trust + (finance.stock_market_index - 1.0) * world.coefficients.stock_market_trust * dt / 365.0,
                        0.0,
                    ),
                    1.0,
                )
                if social.public_trust != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Social",
                        field="public_trust", old_value=old, new_value=social.public_trust,
                        domain=self.name, trigger="continuous:stock_market_trust",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (social,) in world.get_entities_with(Social):
            if social.unrest_level > 0.7 and self._can_fire(eid, "protest", current_time, cooldown=7.0):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="protest",
                    source=eid, target=None,
                    payload={"unrest_level": social.unrest_level},
                    caused_by=[],
                ))
            if social.stability_index < 0.2 and self._can_fire(eid, "social_crisis", current_time, cooldown=30.0):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="social_crisis",
                    source=eid, target=None,
                    payload={"stability_index": social.stability_index},
                    caused_by=[],
                ))
                # Chain 2: authoritarian crackdown when stability collapses
                profile = world.get_component(eid, BehaviorProfile)
                if profile and profile.aggression > 0.5:
                    events.append(SimEvent(
                        time=0.0, priority=1, event_type="crackdown",
                        source=eid, target=None, payload={}, caused_by=[],
                    ))
        return events
