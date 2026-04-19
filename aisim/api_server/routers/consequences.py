from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from aisim.api_server.db import db_execute_one
from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.locks import get_session_lock

router = APIRouter()


def _compute_cascade(sess, source_node: dict, event_id: str, tick: int,
                     max_depth: int) -> dict[str, Any]:
    """Blocking body for consequence cascade — runs in a worker thread.

    Queries the Kuzu graph for AFFECTS edges from *event_id* up to
    *max_depth* hops.  Degrades gracefully on any exception.
    """
    try:
        world = sess.get_world()
        kuzu_conn = world.graph._conn

        # event_id is stored in the Kuzu graph as an integer.
        try:
            eid_int = int(event_id)
        except (ValueError, TypeError):
            eid_int = None

        if eid_int is None:
            return {
                "nodes": [source_node],
                "edges": [],
                "note": "cascade unavailable: event_id is not numeric",
            }

        result = kuzu_conn.execute(
            "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
            "WHERE e.event_id = $eid "
            "AND a.hop_depth <= $max_depth "
            "RETURN x.eid, x.name, a.component, a.field, "
            "a.impact, a.confidence, a.horizon, a.hop_depth, a.path_signature",
            {"eid": eid_int, "max_depth": max_depth},
        )

        nodes: list[dict] = [source_node]
        edges: list[dict] = []
        seen_eids: set[int] = set()

        while result.has_next():
            r = result.get_next()
            affected_eid = int(r[0])
            node_key = f"entity_{affected_eid}"
            if affected_eid not in seen_eids:
                seen_eids.add(affected_eid)
                nodes.append({
                    "event_id": node_key,
                    "event_type": str(r[2]),  # component as event_type proxy
                    "tick": tick,
                    "impact": float(r[4]),
                    "domain": str(r[2]),
                    "confidence": float(r[5]),
                    "entity_eid": affected_eid,
                    "entity_name": str(r[1]),
                    "field": str(r[3]),
                    "horizon": str(r[6]),
                    "hop_depth": int(r[7]),
                })
            edges.append({
                "from": event_id,
                "to": node_key,
                "weight": float(r[4]),
                "rule": str(r[8]) if r[8] else None,
            })

        return {"nodes": nodes, "edges": edges}

    except Exception as exc:  # noqa: BLE001
        # Degrade gracefully: return the source event with empty cascade.
        return {
            "nodes": [source_node],
            "edges": [],
            "note": f"cascade unavailable: {exc}",
        }


@router.get("/sessions/{session_id}/consequences")
async def get_cascade(
    session_id: str,
    request: Request,
    event_id: str = Query(..., description="The event_id to trace consequences from"),
    tick: int = Query(..., ge=0, description="Tick context (used for URL consistency; cascade DAG structure is time-invariant)"),
    max_depth: int = Query(5, ge=1, le=20, description="Maximum hop depth for cascade traversal"),
) -> dict[str, Any]:
    """Return the cascade DAG for a given event as {nodes, edges}.

    Nodes are entities affected by the event; edges are AFFECTS relationships
    in the graph.  When the graph is not reachable (session not yet rehydrated
    or no AFFECTS data recorded), returns the source event node with an empty
    edge list and a ``note`` field explaining the gap.

    World access is serialised per-session via an ``asyncio.Lock`` and
    offloaded to a worker thread via ``asyncio.to_thread``, preventing
    thread-pool starvation when multiple dashboard requests arrive concurrently.
    """
    sessions = request.app.state.sessions
    sess = sessions.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    sessions.touch(session_id)

    duck = request.app.state.db

    # `tick` is accepted for URL consistency with other session-scoped endpoints;
    # cascade DAG structure is time-invariant so filtering by tick is not applied.

    # Verify the event exists in the DuckDB event log (cheap, no world access).
    row = db_execute_one(
        duck,
        "SELECT event_id, event_type, tick FROM session_events "
        "WHERE session_id = ? AND event_id = ?",
        [session_id, event_id],
    )
    if row is None:
        raise HTTPException(status_code=404, detail="event not found")

    source_node = {
        "event_id": row[0],
        "event_type": row[1],
        "tick": int(row[2]),
        "impact": 0.0,
        "domain": None,
        "confidence": 1.0,
    }

    # Per-session lock: serialize Kuzu access and offload to a worker thread.
    lock = get_session_lock(request.app, session_id)
    async with lock:
        return await asyncio.to_thread(
            _compute_cascade, sess, source_node, event_id, tick, max_depth,
        )
