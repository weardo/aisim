from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph import DependencyGraph


class Domain(Protocol):
    name: str
    owns: list[type]
    reads: list[type]
    heartbeat_interval: float

    def handle_event(self, event: SimEvent, world: WorldState) -> list[StateChange]: ...
    def update_continuous(self, world: WorldState, dt: float, graph: DependencyGraph) -> list[StateChange]: ...
    def check_thresholds(self, world: WorldState, current_time: float = 0.0) -> list[SimEvent]: ...
