from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


class GraphCache:
    """Per-tick read-through cache over GraphStore.

    Domains query this instead of GraphStore directly. The first call for a
    given query kind performs ONE bulk Kuzu query and memoizes the result;
    subsequent per-entity lookups read from memory. This makes domain code
    simple (`cache.is_sanctioned(eid)`) while avoiding the N+1 query problem
    when domains iterate over every entity each tick.

    Lifetime: one GraphCache per tick. TickProcessor creates a fresh cache
    at the start of each process_tick / process_heartbeat call. Mutations
    to the underlying GraphStore during a tick are NOT reflected in the
    cache — this is by design: domains see a consistent snapshot of the
    graph for the duration of their update.

    Write-through: cache mutations (e.g. set_tension) pass through to the
    underlying GraphStore AND invalidate the relevant cached slice, so
    subsequent reads in the same tick see the updated value.

    Fallback: any attribute not defined on GraphCache is proxied to the
    underlying GraphStore. Read methods (add_edge, etc.) that don't benefit
    from caching just fall through.
    """

    def __init__(self, store: GraphStore) -> None:
        self._store = store
        self._upstream_map: dict[int, list[dict]] | None = None
        self._sanctioned: set[int] | None = None
        self._tensions: dict[int, dict[int, float]] | None = None

    # ------------------------------------------------------------------
    # Cached read methods — domains call these
    # ------------------------------------------------------------------

    def get_upstream(self, eid: int) -> list[dict]:
        """Return upstream trade dependencies for eid (cached)."""
        if self._upstream_map is None:
            self._upstream_map = self._store.get_all_upstream_map()
        return self._upstream_map.get(eid, [])

    def is_sanctioned(self, eid: int) -> bool:
        """Return True if eid has any SANCTIONS edges pointing to it (cached)."""
        if self._sanctioned is None:
            self._sanctioned = self._store.get_sanctioned_eids()
        return eid in self._sanctioned

    def get_all_tensions(self, eid: int) -> dict[int, float]:
        """Return {target_eid: tension} for all non-immutable RIVALS from eid (cached)."""
        if self._tensions is None:
            self._tensions = self._store.get_all_tensions_map(include_immutable=False)
        return self._tensions.get(eid, {})

    def get_tension(self, source_eid: int, target_eid: int) -> float:
        """Return RIVALS tension between two entities (cached)."""
        return self.get_all_tensions(source_eid).get(target_eid, 0.0)

    # ------------------------------------------------------------------
    # Write-through methods — pass through and invalidate the cache slice
    # ------------------------------------------------------------------

    def set_tension(
        self,
        source_eid: int,
        target_eid: int,
        tension: float,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.set_tension(
            source_eid, target_eid, tension,
            tick=tick, event_id=event_id,
        )
        self._tensions = None  # invalidate cached tensions

    def bulk_update_tensions(
        self,
        updates: list[tuple[int, int, float, bool]],
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        """Pass-through to the underlying store, then invalidate tension cache."""
        self._store.bulk_update_tensions(
            updates, tick=tick, event_id=event_id,
        )
        self._tensions = None

    def add_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        properties: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.add_edge(
            edge_type, source_eid, target_eid, properties,
            tick=tick, event_id=event_id,
        )
        if edge_type == "SANCTIONS":
            self._sanctioned = None
        elif edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    def update_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        updates: dict,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.update_edge(
            edge_type, source_eid, target_eid, updates,
            tick=tick, event_id=event_id,
        )
        if edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    def remove_edge(
        self,
        edge_type: str,
        source_eid: int,
        target_eid: int,
        tick: float = 0.0,
        event_id: int | None = None,
    ) -> None:
        self._store.remove_edge(
            edge_type, source_eid, target_eid,
            tick=tick, event_id=event_id,
        )
        if edge_type == "SANCTIONS":
            self._sanctioned = None
        elif edge_type == "TRADES_WITH":
            self._upstream_map = None
        elif edge_type == "RIVALS":
            self._tensions = None

    # ------------------------------------------------------------------
    # Fallback proxy — anything not cached goes straight to GraphStore
    # ------------------------------------------------------------------

    def __getattr__(self, name: str):
        """Proxy any uncached method to the underlying GraphStore."""
        return getattr(self._store, name)
