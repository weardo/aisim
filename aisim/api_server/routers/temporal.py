from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.locks import get_session_lock


router = APIRouter()

# Edge types exposed in the dashboard's Snapshot.relationships list.
_RELATIONSHIP_EDGE_TYPES: tuple[str, ...] = (
    "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
    "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
)

# Map edge type → the property used as "strength" in the Snapshot schema.
# Falls back to 1.0 when none of these properties is present on an edge.
_STRENGTH_PROP: dict[str, str] = {
    "TRADES_WITH": "weight",
    "ALLIED_WITH": "strength",
    "RIVALS": "tension",
    "SANCTIONS": "weight",
    "SUPPLIES": "weight",
    "CULTURAL_TIES": "affinity",
    "INFLUENCES": "strength",
    "BORDERS": "weight",
}


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


def _read_components_at_tick(
    checkpoint_dir: str,
    tick: float,
) -> dict[int, dict[str, dict[str, object]]]:
    """Read component state from the nearest components checkpoint <= tick.

    Returns ``{eid: {component_name: {field: value}}}`` without touching
    the esper ECS — safe to call from any thread or request handler.
    Returns an empty dict when no checkpoint exists.
    """
    import pyarrow.parquet as pq

    from aisim.engine.checkpoint_writer import CheckpointManager

    mgr = CheckpointManager(checkpoint_dir)
    ckpt_tick = mgr.nearest_before(tick)
    if ckpt_tick is None or not mgr.has_components(ckpt_tick):
        return {}

    path = mgr.components_path_for(ckpt_tick)
    try:
        table = pq.read_table(path)
    except Exception:
        return {}

    grouped: dict[int, dict[str, dict[str, object]]] = {}
    for row in table.to_pylist():
        eid = int(row["eid"])
        comp = row["component"]
        value = (
            row["value_num"] if row.get("value_num") is not None
            else row["value_str"] if row.get("value_str") is not None
            else row.get("value_bool")
        )
        grouped.setdefault(eid, {}).setdefault(comp, {})[row["field"]] = value

    return grouped


def _read_relationships_at_tick(
    world,
    tick: float,
    checkpoint_dir: str,
) -> list[dict]:
    """Build the relationships list from the temporal graph view at `tick`.

    Returns ``[{source, target, type, strength}]``.
    Closes the temporary graph view before returning.
    """
    relationships: list[dict] = []
    try:
        view = world.graph.state_at(tick=float(tick), checkpoint_dir=checkpoint_dir)
    except Exception:
        return relationships

    try:
        for et in _RELATIONSHIP_EDGE_TYPES:
            strength_col = _STRENGTH_PROP.get(et, "weight")
            try:
                rows = view._conn.execute(
                    f"MATCH (a:Entity)-[r:{et}]->(b:Entity) "
                    f"RETURN a.eid, b.eid, r.{strength_col}"
                )
            except Exception:
                continue
            while rows.has_next():
                r = rows.get_next()
                strength = r[2]
                if strength is None:
                    strength = 1.0
                relationships.append({
                    "source": str(r[0]),
                    "target": str(r[1]),
                    "type": et,
                    "strength": float(strength),
                })
    finally:
        try:
            view.close()
        except Exception:
            pass

    return relationships


@router.get("/session/{session_id}/timeline/{tick}", status_code=202)
def timeline(
    session_id: str, tick: float, request: Request,
    components: str | None = Query(default=None),
    edges: str | None = Query(default=None),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs
    component_filter = components.split(",") if components else None
    edge_filter = edges.split(",") if edges else None

    def _run():
        world = sess.get_world()
        checkpoint_dir = getattr(world, "_checkpoint_dir", None) or ""
        view = world.graph.state_at(
            tick=float(tick),
            checkpoint_dir=checkpoint_dir,
        )
        try:
            entity_rows = view._conn.execute(
                "MATCH (e:Entity) RETURN e.eid, e.name"
            )
            entities: dict[str, dict] = {}
            while entity_rows.has_next():
                r = entity_rows.get_next()
                entities[str(r[1])] = {"eid": int(r[0])}

            edge_types = edge_filter or [
                "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
                "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
            ]
            edges_out: dict[str, list] = {}
            for et in edge_types:
                rows = view._conn.execute(
                    f"MATCH (a:Entity)-[r:{et}]->(b:Entity) "
                    f"RETURN a.eid, b.eid"
                )
                typed = []
                while rows.has_next():
                    r = rows.get_next()
                    typed.append({"src_eid": int(r[0]),
                                   "tgt_eid": int(r[1])})
                edges_out[et] = typed
            return {"tick": float(tick),
                     "entities": entities,
                     "edges": edges_out,
                     "filters": {"components": component_filter,
                                  "edges": edge_filter}}
        finally:
            view.close()

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/timeline/{tick}",
        session_id=session_id,
    )
    return {"job_id": job_id}


def _compute_state_snapshot(sess, session_id: str, branch_id: str, tick: int) -> dict:
    """Blocking body of the state snapshot — runs in a worker thread.

    Reads the nearest ECS checkpoint and the Kuzu graph temporal view, then
    assembles the Snapshot dict.  Returns a dict with an ``"error"`` key on
    any exception so the caller can degrade gracefully without caching.
    """
    try:
        world = sess.get_world()
        checkpoint_dir: str = getattr(world, "_checkpoint_dir", None) or ""

        # ------------------------------------------------------------------
        # 1. Components: read from nearest components checkpoint <= tick
        # ------------------------------------------------------------------
        comp_data = _read_components_at_tick(checkpoint_dir, float(tick))

        # ------------------------------------------------------------------
        # 2. Entity metadata: names + types from the Kuzu graph and registry
        # ------------------------------------------------------------------
        id_to_name: dict[int, str] = getattr(world.registry, "_id_to_name", {})

        eid_to_type: dict[int, str] = {}
        try:
            result = world.graph._conn.execute(
                "MATCH (e:Entity) RETURN e.eid, e.entity_type"
            )
            while result.has_next():
                r = result.get_next()
                eid_to_type[int(r[0])] = str(r[1]) if r[1] else "entity"
        except Exception:
            pass

        all_eids: set[int] = set(id_to_name.keys()) | set(comp_data.keys())

        entities = []
        for eid in sorted(all_eids):
            name = id_to_name.get(eid, str(eid))
            entity_type = eid_to_type.get(eid, "entity")
            components = comp_data.get(eid, {})
            entities.append({
                "id": str(eid),
                "name": name,
                "type": entity_type,
                # "domain" is not stored as a first-class field; derive a
                # best-effort value from whichever component is present,
                # or fall back to entity_type (e.g. "nation", "corporation").
                "domain": entity_type,
                "components": components,
            })

        # ------------------------------------------------------------------
        # 3. Relationships: from graph temporal view
        # ------------------------------------------------------------------
        relationships = _read_relationships_at_tick(world, float(tick), checkpoint_dir)

    except Exception as exc:
        # Graceful degradation — return a valid but empty Snapshot.
        # The "error" key prevents caching so transient failures can be retried.
        return {
            "session_id": session_id,
            "branch_id": branch_id,
            "tick": tick,
            "entities": [],
            "relationships": [],
            "error": str(exc),
        }

    return {
        "session_id": session_id,
        "branch_id": branch_id,
        "tick": tick,
        "entities": entities,
        "relationships": relationships,
    }


@router.get("/session/{session_id}/state")
async def get_state_at_tick(
    session_id: str,
    request: Request,
    tick: int = Query(..., ge=0),
    branch_id: str = Query(default="main"),
):
    """Async ECS snapshot at a specific tick for dashboard views.

    Returns a ``Snapshot`` object compatible with the dashboard's
    ``useTickSnapshot`` hook:

    .. code-block:: json

        {
            "session_id": "...",
            "branch_id": "main",
            "tick": 5,
            "entities": [
                {
                    "id": "1",
                    "name": "usa",
                    "type": "nation",
                    "domain": "geopolitics",
                    "components": {"Economy": {"gdp": 25.3, ...}, ...}
                }
            ],
            "relationships": [
                {"source": "1", "target": "2", "type": "TRADES_WITH", "strength": 0.8}
            ]
        }

    Components come from the nearest ECS checkpoint <= ``tick``.
    Relationships come from the graph temporal view at ``tick``.
    Both degrade gracefully to empty lists on error.

    Responses are cached by ``(session_id, tick)`` in the per-process LRU
    cache on ``app.state.state_cache`` (max 1000 entries).  Error responses
    are never cached so transient failures can be retried.  The cache is
    invalidated when the session is deleted.

    Concurrent requests for the same session serialize via a per-session
    ``asyncio.Lock`` — requests await the lock without holding a FastAPI
    thread, so unrelated endpoints (e.g. ``GET /api/sessions``) are never
    starved by world-reading I/O.
    """
    # 1. Cache hit: short-circuit — no lock acquired, no thread borrowed.
    cache = request.app.state.state_cache
    cached = cache.get(session_id, tick)
    if cached is not None:
        return cached

    # 2. Session existence check — cheap DuckDB lookup only.
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)

    # 3. Per-session lock: serialize Kuzu/Parquet access for this session.
    #    Waiters release the event-loop thread while blocked — they do NOT
    #    hold a FastAPI anyio thread during the wait.
    lock = get_session_lock(request.app, session_id)
    async with lock:
        # Double-check cache inside the lock: another waiter may have already
        # computed (and cached) the result while we were waiting.
        cached = cache.get(session_id, tick)
        if cached is not None:
            return cached

        # 4. Offload blocking I/O to a worker thread; await frees the event loop.
        response = await asyncio.to_thread(
            _compute_state_snapshot, sess, session_id, branch_id, tick,
        )

    # Cache only successful responses (no "error" key).
    if "error" not in response:
        cache.put(session_id, tick, response)
    return response
