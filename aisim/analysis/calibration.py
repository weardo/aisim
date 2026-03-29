from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CalibrationEntry:
    entity: str
    field: str
    simulated: float
    actual: float
    drift: float
    rating: str  # "green", "yellow", "red"


class CalibrationReport:
    def __init__(self) -> None:
        self._entries: list[CalibrationEntry] = []
        self._lookup: dict[tuple[str, str], CalibrationEntry] = {}

    def add(self, entry: CalibrationEntry) -> None:
        self._entries.append(entry)
        self._lookup[(entry.entity, entry.field)] = entry

    def get_drift(self, entity: str, field: str) -> float:
        entry = self._lookup.get((entity, field))
        return entry.drift if entry else -1.0

    def get_rating(self, entity: str, field: str) -> str:
        entry = self._lookup.get((entity, field))
        return entry.rating if entry else "unknown"

    def summary(self) -> str:
        lines = []
        green = sum(1 for e in self._entries if e.rating == "green")
        yellow = sum(1 for e in self._entries if e.rating == "yellow")
        red = sum(1 for e in self._entries if e.rating == "red")
        lines.append(f"Calibration: {green} green, {yellow} yellow, {red} red ({len(self._entries)} total)")
        for e in sorted(self._entries, key=lambda x: -x.drift):
            lines.append(f"  [{e.rating:6s}] {e.entity}.{e.field}: "
                         f"sim={e.simulated:.2e} actual={e.actual:.2e} drift={e.drift:.1%}")
        return "\n".join(lines)


def _rate_drift(drift: float) -> str:
    if drift < 0.05:
        return "green"
    elif drift < 0.20:
        return "yellow"
    return "red"


def compute_calibration(
    simulated: dict[str, dict[str, float]],
    actual: dict[str, dict[str, float]],
) -> CalibrationReport:
    report = CalibrationReport()
    for entity, fields in actual.items():
        sim_fields = simulated.get(entity, {})
        for field_name, actual_value in fields.items():
            sim_value = sim_fields.get(field_name)
            if sim_value is None or actual_value == 0:
                continue
            drift = abs(sim_value - actual_value) / abs(actual_value)
            report.add(CalibrationEntry(
                entity=entity, field=field_name,
                simulated=sim_value, actual=actual_value,
                drift=drift, rating=_rate_drift(drift),
            ))
    return report
