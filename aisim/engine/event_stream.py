from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Iterator

from aisim.engine.event_bus import SimEvent


@dataclass
class _Recurrence:
    event_type: str
    source_eid: int
    interval_ticks: float


class EventStream:
    """Unified priority queue for all simulation events.

    Events are ordered by (time, priority, insertion_order). Lower priority
    number = fires first among events at the same tick. Insertion order
    breaks ties deterministically, so identical-time events fire in
    enqueue order.

    Replaces SimulationClock + ad-hoc heartbeat scheduling. All event
    sources (scenario YAML, GDELT, scheduled recurring, cascade-triggered,
    threshold, hypothetical) flow through this single queue.

    The stream also tracks simulation time: `now` advances as events are
    consumed by `next()` / `drain_until()`.
    """

    def __init__(self, initial_time: float = 0.0) -> None:
        self._queue: list[tuple[float, int, int, SimEvent]] = []
        self._counter: int = 0
        self._now: float = initial_time
        self._recurrences: dict[str, _Recurrence] = {}

    @property
    def now(self) -> float:
        return self._now

    def enqueue(self, event: SimEvent) -> None:
        """Insert an event into the queue. O(log N)."""
        heapq.heappush(
            self._queue,
            (event.time, event.priority, self._counter, event),
        )
        self._counter += 1

    def next(self) -> SimEvent | None:
        """Pop and return the earliest event. Advances `now`. If the event
        is registered as recurring, automatically enqueue the next occurrence.
        """
        if not self._queue:
            return None
        time, _pri, _ctr, event = heapq.heappop(self._queue)
        self._now = time
        rec = self._recurrences.get(event.event_type)
        if rec is not None and event.origin == "scheduled":
            self.enqueue(
                self._build_recurring(event.event_type, time + rec.interval_ticks)
            )
        return event

    def peek(self) -> float:
        """Return the tick of the next event, or inf if empty. Does not pop."""
        if not self._queue:
            return float("inf")
        return self._queue[0][0]

    def is_empty(self) -> bool:
        return not self._queue

    def drain_until(self, cutoff_tick: float) -> Iterator[SimEvent]:
        """Yield events in order while their tick <= cutoff_tick."""
        while self._queue and self._queue[0][0] <= cutoff_tick:
            yield self.next()  # type: ignore[misc]

    def schedule_recurring(
        self,
        event_type: str,
        source_eid: int,
        interval_ticks: float,
        start_tick: float,
    ) -> None:
        """Register a recurring event. Enqueues the first occurrence at
        `start_tick` and auto-enqueues each subsequent occurrence as the
        previous one is consumed. All recurring events carry origin="scheduled".
        """
        self._recurrences[event_type] = _Recurrence(
            event_type=event_type,
            source_eid=source_eid,
            interval_ticks=interval_ticks,
        )
        self.enqueue(self._build_recurring(event_type, start_tick))

    def _build_recurring(self, event_type: str, tick: float) -> SimEvent:
        rec = self._recurrences[event_type]
        return SimEvent(
            time=tick, priority=2, event_type=event_type,
            source=rec.source_eid, target=None,
            payload={}, caused_by=[], origin="scheduled",
        )
