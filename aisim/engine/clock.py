from __future__ import annotations

import heapq
from typing import Callable


class SimulationClock:
    """Event-driven simulation clock using a priority heap queue.

    Events are ordered by (time, priority, insertion_order) for deterministic
    processing. Lower priority number = higher priority.
    """

    def __init__(self, initial_time: float = 0.0) -> None:
        self._now: float = initial_time
        self._queue: list[tuple[float, int, int, Callable]] = []
        self._counter: int = 0

    @property
    def now(self) -> float:
        return self._now

    def schedule(self, time: float, priority: int, callback: Callable[[float], None]) -> None:
        heapq.heappush(self._queue, (time, priority, self._counter, callback))
        self._counter += 1

    def peek(self) -> float:
        if not self._queue:
            return float("inf")
        return self._queue[0][0]

    def step(self) -> bool:
        """Process the next event. Returns False if no events remain."""
        if not self._queue:
            return False
        time, _priority, _counter, callback = heapq.heappop(self._queue)
        self._now = time
        callback(time)
        return True

    def advance_to(self, until: float) -> None:
        """Process all events up to and including the given time."""
        while self._queue and self._queue[0][0] <= until:
            self.step()
        self._now = until
