from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass


@dataclass
class Anomaly:
    entity_id: int
    field: str
    anomaly_type: str
    detail: str


class AnomalyDetector:
    def __init__(self, oscillation_window: int = 10, oscillation_threshold: int = 4,
                 outlier_sigma: float = 3.0, min_history_for_outlier: int = 5) -> None:
        self._oscillation_window = oscillation_window
        self._oscillation_threshold = oscillation_threshold
        self._outlier_sigma = outlier_sigma
        self._min_history = min_history_for_outlier
        self._history: dict[tuple[int, str], deque[float]] = {}

    def record_delta(self, entity_id: int, field: str, delta: float) -> None:
        key = (entity_id, field)
        if key not in self._history:
            self._history[key] = deque(maxlen=max(self._oscillation_window, 50))
        self._history[key].append(delta)

    def check(self, entity_id: int, field: str) -> list[Anomaly]:
        anomalies: list[Anomaly] = []
        key = (entity_id, field)
        history = self._history.get(key)
        if not history:
            return anomalies

        recent = list(history)[-self._oscillation_window:]
        if len(recent) >= self._oscillation_window:
            flips = sum(1 for i in range(1, len(recent)) if recent[i] * recent[i - 1] < 0)
            if flips >= self._oscillation_threshold:
                anomalies.append(Anomaly(entity_id=entity_id, field=field, anomaly_type="oscillation",
                    detail=f"{flips} sign flips in last {self._oscillation_window} values"))

        if len(history) >= self._min_history:
            values = list(history)
            last = values[-1]
            prior = values[:-1]
            mean = sum(prior) / len(prior)
            variance = sum((x - mean) ** 2 for x in prior) / len(prior)
            std = math.sqrt(variance) if variance > 0 else 0
            if std > 0 and abs(last - mean) > self._outlier_sigma * std:
                anomalies.append(Anomaly(entity_id=entity_id, field=field, anomaly_type="outlier",
                    detail=f"delta={last:.2e}, mean={mean:.2e}, std={std:.2e}"))

        return anomalies

    def check_all(self) -> list[Anomaly]:
        anomalies: list[Anomaly] = []
        for (entity_id, field) in self._history:
            anomalies.extend(self.check(entity_id, field))
        return anomalies
