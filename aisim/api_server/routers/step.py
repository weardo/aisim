from __future__ import annotations
import asyncio
from fastapi import APIRouter, Query, Request
from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.locks import get_session_lock

router = APIRouter()


def _do_step(sess, session_id: str, ticks: int, duck) -> dict:
    """Run `ticks` ticks on the session's world, capturing events + AFFECTS edges written during the run."""
    world = sess.get_world()
    world.quiet = True

    # Collect events emitted during this step
    emitted: list[dict] = []
    def _capture(event):
        emitted.append({
            "tick": int(event.time),
            "event_type": str(event.event_type),
            "event_id": getattr(event, "event_id", None),
            "origin": getattr(event, "origin", None),
        })
    # Chain with any existing event sink so persist-to-session_events keeps working
    prev_sink = getattr(world, "_event_sink", None)
    def _combined(event):
        if prev_sink is not None:
            try: prev_sink(event)
            except Exception: pass
        _capture(event)
    world._event_sink = _combined

    # Snapshot AFFECTS-edge count before and after to tell the frontend what cascaded
    affects_before = 0
    try:
        r = world.graph._conn.execute("MATCH (a:Event)-[r:AFFECTS]->(b:Entity) RETURN COUNT(r)")
        row = r.get_next()
        if row is not None:
            affects_before = int(row[0])
    except Exception:
        pass

    start_tick = world.stream.now
    target_tick = start_tick + ticks
    try:
        # Respect scenario duration cap
        original_duration = world.scenario.duration_ticks
        world.scenario.duration_ticks = max(original_duration, target_tick)
        world.run_to(target_tick)
        world.scenario.duration_ticks = original_duration
    finally:
        world._event_sink = prev_sink

    # Which AFFECTS edges were added during this step? Pull the recent ones
    # (naive but works): just return count delta for now; a future improvement
    # is to timestamp AFFECTS edges and return the new ones specifically.
    affects_after = 0
    new_affects: list[dict] = []
    try:
        r = world.graph._conn.execute("MATCH (a:Event)-[r:AFFECTS]->(b:Entity) RETURN COUNT(r)")
        row = r.get_next()
        if row is not None:
            affects_after = int(row[0])
        # For the affected-edges list, return the AFFECTS edges involving events
        # emitted during this step (they are the freshest cascade edges).
        new_event_ids = [e["event_id"] for e in emitted if isinstance(e.get("event_id"), int)]
        if new_event_ids:
            ids_list = ",".join(str(i) for i in new_event_ids)
            r = world.graph._conn.execute(
                f"MATCH (e:Event)-[a:AFFECTS]->(x:Entity) WHERE e.event_id IN [{ids_list}] RETURN e.event_id, x.eid, x.name"
            )
            while r.has_next():
                row = r.get_next()
                new_affects.append({
                    "event_id": int(row[0]),
                    "entity_eid": int(row[1]),
                    "entity_name": str(row[2]) if row[2] else None,
                })
    except Exception:
        pass

    return {
        "from_tick": start_tick,
        "to_tick": world.stream.now,
        "events": emitted,
        "affects_added": affects_after - affects_before,
        "new_affects": new_affects,
    }


@router.post("/session/{session_id}/step")
async def step(
    session_id: str,
    request: Request,
    ticks: int = Query(1, ge=1, le=10),
) -> dict:
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)

    duck = request.app.state.db

    # Serialize per-session world access (same lock as state endpoint)
    lock = get_session_lock(request.app, session_id)
    async with lock:
        result = await asyncio.to_thread(_do_step, sess, session_id, ticks, duck)

    # Invalidate the state-cache for this session since tick advanced
    try:
        request.app.state.state_cache.invalidate_session(session_id)
    except Exception:
        pass

    return result
