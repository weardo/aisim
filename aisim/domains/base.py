from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from aisim.engine.consequence_map import AttributeEffect
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph_store import GraphStore


class Domain(Protocol):
    name: str
    owns: list[type]
    reads: list[type]
    heartbeat_interval: float

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]: ...
    def update_continuous(self, world: WorldState, dt: float, graph: GraphStore) -> list[StateChange]: ...
    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]: ...

    def compute_cascade_effect(
        self,
        entity_eid: int,
        path: list[tuple[str, dict]],
        attenuation: float,
        event: SimEvent,
        world: WorldState,
    ) -> list[AttributeEffect]:
        """Return per-attribute effects for `entity_eid` reached via `path`.

        Default: empty list. Domains that want to participate in cascade
        analysis override this. Because Python Protocols don't enforce
        method presence for runtime compatibility, existing domains that
        don't implement this method will work fine — the ConsequenceEngine
        treats AttributeError as an empty effect list.
        """
        ...
