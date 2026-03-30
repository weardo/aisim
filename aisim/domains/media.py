from __future__ import annotations

from aisim.components.media import Media
from aisim.components.social import Social
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph import DependencyGraph


class MediaDomain:
    name = "media"
    owns = [Media]
    reads = [Social]
    event_types = {"disinformation_campaign", "press_crackdown", "media_liberalization", "protest", "social_media_trend"}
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

        if event.event_type == "protest":
            media = world.get_component(event.source, Media)
            if media is not None:
                old = media.disinformation_level
                media.disinformation_level = min(media.disinformation_level + 0.05, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source, component="Media",
                    field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
            return changes

        if event.event_type == "social_media_trend":
            media = world.get_component(event.source, Media)
            if media is not None:
                intensity = event.payload.get("intensity", 0.5)
                old = media.disinformation_level
                media.disinformation_level = min(media.disinformation_level + intensity * 0.1, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=event.source, component="Media",
                    field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
            return changes

        if event.event_type == "disinformation_campaign":
            # Target's disinformation level increases
            target_id = event.target if event.target is not None else event.source
            media = world.get_component(target_id, Media)
            if media is not None:
                old = media.disinformation_level
                media.disinformation_level = min(media.disinformation_level + 0.1, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=target_id, component="Media",
                    field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        elif event.event_type == "press_crackdown":
            eid = event.source
            media = world.get_component(eid, Media)
            if media is not None:
                old_freedom = media.press_freedom
                old_control = media.state_media_control
                media.press_freedom = max(media.press_freedom - 0.1, 0.0)
                media.state_media_control = min(media.state_media_control + 0.1, 1.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Media",
                    field="press_freedom", old_value=old_freedom, new_value=media.press_freedom,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Media",
                    field="state_media_control", old_value=old_control, new_value=media.state_media_control,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        elif event.event_type == "media_liberalization":
            eid = event.source
            media = world.get_component(eid, Media)
            if media is not None:
                old_freedom = media.press_freedom
                old_control = media.state_media_control
                media.press_freedom = min(media.press_freedom + 0.05, 1.0)
                media.state_media_control = max(media.state_media_control - 0.05, 0.0)
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Media",
                    field="press_freedom", old_value=old_freedom, new_value=media.press_freedom,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))
                changes.append(StateChange(
                    tick=event.time, entity_id=eid, component="Media",
                    field="state_media_control", old_value=old_control, new_value=media.state_media_control,
                    domain=self.name, trigger=f"event:{event.event_type}",
                    caused_by=event.caused_by,
                ))

        return changes

    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]:
        changes: list[StateChange] = []

        for eid, (media,) in world.get_entities_with(Media):
            social = world.get_component(eid, Social)

            # Disinformation grows with state control
            old = media.disinformation_level
            media.disinformation_level = min(
                media.disinformation_level + media.state_media_control * 0.0002 * dt, 1.0
            )
            if media.disinformation_level != old:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Media",
                    field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                    domain=self.name, trigger="continuous:state_control_disinfo",
                ))

            # Disinformation decays with press freedom
            old = media.disinformation_level
            media.disinformation_level = max(
                media.disinformation_level - media.press_freedom * 0.0001 * dt, 0.0
            )
            if media.disinformation_level != old:
                changes.append(StateChange(
                    tick=0.0, entity_id=eid, component="Media",
                    field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                    domain=self.name, trigger="continuous:press_freedom_reduces_disinfo",
                ))

            # High unrest increases disinformation (propaganda from both sides)
            if social is not None and social.unrest_level > 0.3:
                old = media.disinformation_level
                media.disinformation_level = min(
                    media.disinformation_level + 0.0001 * dt, 1.0
                )
                if media.disinformation_level != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Media",
                        field="disinformation_level", old_value=old, new_value=media.disinformation_level,
                        domain=self.name, trigger="continuous:unrest_increases_disinfo",
                    ))

            # Internet penetration grows slowly (only if < 0.95)
            if media.internet_penetration < 0.95:
                old = media.internet_penetration
                media.internet_penetration = min(
                    media.internet_penetration + 0.00005 * dt, 1.0
                )
                if media.internet_penetration != old:
                    changes.append(StateChange(
                        tick=0.0, entity_id=eid, component="Media",
                        field="internet_penetration", old_value=old, new_value=media.internet_penetration,
                        domain=self.name, trigger="continuous:internet_growth",
                    ))

        return changes

    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]:
        events: list[SimEvent] = []
        for eid, (media,) in world.get_entities_with(Media):
            if media.disinformation_level > 0.8 and self._can_fire(eid, "information_crisis", current_time):
                events.append(SimEvent(
                    time=0.0, priority=1, event_type="information_crisis",
                    source=eid, target=None,
                    payload={"disinformation_level": media.disinformation_level},
                    caused_by=[],
                ))
        return events
