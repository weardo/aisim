from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class SimEvent:
    time: float
    priority: int  # 0=urgent, 1=normal, 2=low (heartbeat)
    event_type: str
    source: int
    target: int | None
    payload: dict[str, Any]
    caused_by: list[str] = field(default_factory=list)
    origin: str = "scenario"  # scenario | scheduled | gdelt | cascade | threshold | hypothetical
    chain_depth: int = 0  # depth in event->triggers->event chains
    event_id: int | None = None  # assigned when persisted to Kuzu


@dataclass
class StateChange:
    tick: float
    entity_id: int
    component: str
    field: str
    old_value: Any
    new_value: Any
    domain: str
    trigger: str
    caused_by: list[str] = field(default_factory=list)


EventHandler = Callable[[SimEvent], None]


class EventBus:
    """Publish-subscribe event bus for discrete simulation events."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = {}

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)

    def publish(self, event: SimEvent) -> None:
        for handler in self._subscribers.get(event.event_type, []):
            handler(event)
