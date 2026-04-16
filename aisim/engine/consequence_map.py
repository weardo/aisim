from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AttributeEffect:
    """A per-attribute impact returned by a domain's compute_cascade_effect.

    Used internally by the ConsequenceEngine to represent what a domain
    thinks should happen to one attribute of one entity for one path.
    """
    component: str
    field: str
    delta: float
    horizon: str  # "immediate" | "medium" | "long"


@dataclass
class Consequence:
    """One entry in a ConsequenceMap — an observed effect on one attribute
    of one entity. Carries enough metadata for both the simulation
    (to apply the effect) and the analyst (to understand it).
    """
    entity_eid: int
    entity_name: str
    component: str
    field: str
    impact: float
    direction: str  # "increase" | "decrease"
    horizon: str  # "immediate" | "medium" | "long"
    confidence: float
    hop_depth: int
    path: list[str]  # serialized causal chain
    domains_involved: list[str]


@dataclass
class Mutation:
    """A structural-graph edge that was modified by the event's direct
    effect (not a cascade-discovered effect). Populated by handle_event
    instrumentation — Phase 3 only reads these; domains can create them.
    """
    edge_type: str
    source_eid: int
    target_eid: int
    field: str
    old_value: float
    new_value: float


@dataclass
class TriggeredEvent:
    """A cascade-generated event that the ConsequenceEngine wants the
    EventStream to process later.
    """
    event_type: str
    source_eid: int
    target_eid: int | None
    delay_ticks: float
    probability: float
    mechanism: str  # "threshold" | "cascade" | "structural"
    payload: dict


_MAJOR_THRESHOLD = 0.10
_MINOR_THRESHOLD = 0.03


def _classify_magnitude(impact: float) -> str:
    a = abs(impact)
    if a > _MAJOR_THRESHOLD:
        return "major"
    if a > _MINOR_THRESHOLD:
        return "moderate"
    return "minor"


@dataclass
class ConsequenceMap:
    """Dual-purpose output of ConsequenceEngine.process.

    Used both by the simulation main loop (apply consequences to state,
    enqueue triggered events) and by the analyst-facing API (return as
    JSON to show what an event caused).
    """
    event_id: int
    event_type: str
    source: str
    target: str | None
    tick: float

    consequences: list[Consequence] = field(default_factory=list)
    structural_mutations: list[Mutation] = field(default_factory=list)
    triggered_events: list[TriggeredEvent] = field(default_factory=list)

    def add_consequence(self, c: Consequence) -> None:
        self.consequences.append(c)

    def add_mutation(self, m: Mutation) -> None:
        self.structural_mutations.append(m)

    def add_triggered(self, t: TriggeredEvent) -> None:
        self.triggered_events.append(t)

    def summary(self) -> dict[str, Any]:
        by_horizon = {"immediate": 0, "medium": 0, "long": 0}
        by_magnitude = {"major": 0, "moderate": 0, "minor": 0}
        by_domain: dict[str, int] = {}
        for c in self.consequences:
            if c.horizon in by_horizon:
                by_horizon[c.horizon] += 1
            by_magnitude[_classify_magnitude(c.impact)] += 1
            for d in c.domains_involved:
                by_domain[d] = by_domain.get(d, 0) + 1
        most_affected = sorted(
            (
                {
                    "entity_name": c.entity_name,
                    "component": c.component,
                    "field": c.field,
                    "impact": c.impact,
                }
                for c in self.consequences
            ),
            key=lambda r: abs(r["impact"]),
            reverse=True,
        )[:5]
        return {
            "total_entities_affected": len(self.consequences),
            "by_horizon": by_horizon,
            "by_magnitude": by_magnitude,
            "by_domain": by_domain,
            "most_affected": most_affected,
        }
