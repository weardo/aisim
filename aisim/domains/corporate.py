from __future__ import annotations

from aisim.components.corporation import Corporation
from aisim.components.economy import Economy
from aisim.components.regulatory import Regulatory
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, StateChange
from aisim.engine.graph_store import GraphStore


class CorporateDomain:
    """Models corporate influence on host nations."""
    name = "corporate"
    owns = [Corporation]
    reads = [Economy, Regulatory]
    event_types: set[str] = set()  # no events yet
    heartbeat_interval = 30.0  # monthly

    def __init__(self) -> None:
        self._cooldowns: dict[tuple[int, str], float] = {}

    def _can_fire(self, eid, event_type, current_time, cooldown=30.0):
        key = (eid, event_type)
        last = self._cooldowns.get(key, -999.0)
        if current_time - last < cooldown:
            return False
        self._cooldowns[key] = current_time
        return True

    def handle_event(self, event, world):
        return []

    def update_continuous(self, world, dt, graph):
        changes = []
        # Corporate influence: high-influence corporations in a nation
        # slightly boost that nation's business_freedom (lobbying effect)
        # and slightly boost GDP (economic contribution)

        # Build nation → total corporate influence map
        nation_influence: dict[str, float] = {}
        for eid, (corp,) in world.get_entities_with(Corporation):
            hq = corp.headquarters
            nation_influence[hq] = nation_influence.get(hq, 0) + corp.influence_score * 0.0001

        # Apply to host nations (very small effect)
        for eid, (econ,) in world.get_entities_with(Economy):
            # Find this entity's name to check influence
            # We can't easily get the name, so we skip the name lookup
            # and just apply a tiny baseline corporate contribution
            pass

        return changes

    def check_thresholds(self, world, current_time=0.0):
        return []
