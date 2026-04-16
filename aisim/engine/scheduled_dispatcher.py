from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.domains.base import Domain
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph_store import GraphStore


@dataclass(frozen=True)
class _Route:
    domain_name: str
    dt: float


# Maps scheduled event_type → (target domain.name, dt to pass to update_continuous).
# Keep in sync with recurring registration in World._register_recurring_events.
SCHEDULED_ROUTES: dict[str, _Route] = {
    "economic_daily_update":      _Route(domain_name="economics",    dt=1.0),
    "geopolitical_weekly_review": _Route(domain_name="geopolitics",  dt=7.0),
    "military_weekly_assessment": _Route(domain_name="military",     dt=7.0),
    "demographic_monthly_report": _Route(domain_name="demographics", dt=30.0),
    "technology_monthly_review":  _Route(domain_name="technology",   dt=30.0),
    "energy_weekly_update":       _Route(domain_name="energy",       dt=7.0),
    "climate_quarterly_update":   _Route(domain_name="climate",      dt=90.0),
    "social_biweekly_pulse":      _Route(domain_name="social",       dt=14.0),
    "media_biweekly_cycle":       _Route(domain_name="media",        dt=14.0),
    "regulatory_monthly_review":  _Route(domain_name="regulatory",   dt=30.0),
    "finance_weekly_update":      _Route(domain_name="finance",      dt=7.0),
    "corporate_monthly_report":   _Route(domain_name="corporate",    dt=30.0),
}


class ScheduledEventDispatcher:
    """Routes scheduled events to the correct domain's update_continuous call.

    Scheduled events carry `origin="scheduled"` and their event_type keys
    into SCHEDULED_ROUTES to select the target domain and dt. Unknown event
    types are ignored (return empty list) — this lets the dispatcher be
    safe to call on any event stream without knowing which are scheduled.
    """

    def __init__(self, domains: list["Domain"]) -> None:
        self._domain_by_name: dict[str, "Domain"] = {d.name: d for d in domains}

    def handle(
        self,
        event: "SimEvent",
        world: "WorldState",
        graph: "GraphStore",
    ) -> list["StateChange"]:
        route = SCHEDULED_ROUTES.get(event.event_type)
        if route is None:
            return []
        domain = self._domain_by_name.get(route.domain_name)
        if domain is None:
            return []
        changes = domain.update_continuous(world, dt=route.dt, graph=graph)
        for c in changes:
            c.tick = event.time
        return changes
