from __future__ import annotations

import math
from collections import defaultdict


class VolatilityTracker:
    def __init__(self, decay_rate: float = 0.05, self_weight: float = 0.7) -> None:
        self._decay_rate = decay_rate
        self._self_weight = self_weight
        self._scores: dict[int, float] = {}
        self._pending_changes: dict[int, int] = defaultdict(int)
        self._last_update: float = 0.0

    def record_change(self, entity_id: int, tick: float) -> None:
        self._pending_changes[entity_id] += 1

    def update(self, current_time: float) -> None:
        dt = current_time - self._last_update
        if dt <= 0 and not self._pending_changes:
            return
        if dt > 0:
            decay_factor = math.exp(-self._decay_rate * dt)
            for eid in self._scores:
                self._scores[eid] *= decay_factor
        for eid, count in self._pending_changes.items():
            current = self._scores.get(eid, 0.0)
            change_score = min(count / 10.0, 1.0)
            self._scores[eid] = min(current + self._self_weight * change_score, 1.0)
        self._pending_changes.clear()
        self._last_update = current_time

    def get_score(self, entity_id: int) -> float:
        return self._scores.get(entity_id, 0.0)

    def get_top(self, n: int = 10) -> list[tuple[int, float]]:
        return sorted(self._scores.items(), key=lambda x: x[1], reverse=True)[:n]
