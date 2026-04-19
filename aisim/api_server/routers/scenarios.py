from __future__ import annotations

import json
import logging
import uuid

from fastapi import APIRouter, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import AnalyzeEventRequest, SimulateRequest

logger = logging.getLogger(__name__)

router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


def _json_dumps_safe(obj) -> str:
    """Serialise *obj* to a JSON string. Falls back to str() for non-serialisable fields."""
    if obj is None:
        return "{}"
    try:
        return json.dumps(obj, default=str)
    except Exception:
        return "{}"


@router.post("/session/{session_id}/simulate", status_code=202)
def simulate(session_id: str, req: SimulateRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs
    duck = request.app.state.db  # captured here; cursor opened per-run in worker thread

    # WARM: build the world synchronously now so subsequent /state queries don't race.
    # This takes several seconds for first-time scenario load but moves the wait
    # from the (invisible) /state query to the (visible) Run button.
    _ = sess.get_world()

    def _run():
        world = sess.get_world()
        world.quiet = True

        # Open a per-run DuckDB cursor so the worker thread doesn't share the
        # main connection's active query state with other threads.
        cur = duck.cursor()

        def _persist(event) -> None:
            # Persist ALL events to the Timeline. Events with Kuzu integer IDs
            # (from graph.create_event()) get those as their event_id (cascade-lookupable).
            # Scheduled/heartbeat events (no Kuzu ID) get synthetic IDs so they still
            # appear on the Timeline; clicking them shows "cascade unavailable" gracefully.
            kuzu_id = getattr(event, "event_id", None)
            try:
                if kuzu_id is not None:
                    # Numeric ID from graph.create_event() — cascade-lookupable
                    event_id_str = str(int(kuzu_id))
                else:
                    raise TypeError
            except (TypeError, ValueError):
                # Synthetic ID for heartbeat/scheduled events (no Kuzu ID).
                # Not cascade-lookupable, but still visible on Timeline.
                event_id_str = f"synthetic:{session_id}:{int(event.time)}:{event.event_type}:{uuid.uuid4().hex[:8]}"
            try:
                cur.execute(
                    "INSERT OR IGNORE INTO session_events "
                    "(event_id, session_id, tick, event_type, payload_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [
                        event_id_str,
                        session_id,
                        int(event.time),
                        str(event.event_type),
                        _json_dumps_safe(getattr(event, "payload", None)),
                    ],
                )
            except Exception:
                pass  # never crash the sim on persistence failures

        world._event_sink = _persist
        try:
            if req.duration_ticks is not None:
                world.scenario.duration_ticks = req.duration_ticks
            world.run()
        finally:
            world._event_sink = None

        return {
            "scenario": sess.scenario,
            "duration_ticks": world.scenario.duration_ticks,
            "final_tick": world.stream.now,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/simulate",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/session/{session_id}/analyze", status_code=202)
def analyze(session_id: str, req: AnalyzeEventRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        from aisim.engine.event_bus import SimEvent
        world = sess.get_world()
        try:
            src_eid = world.registry.id_of(req.source) if req.source else None
        except Exception:
            src_eid = None
        try:
            tgt_eid = world.registry.id_of(req.target) if req.target else None
        except Exception:
            tgt_eid = None
        event = SimEvent(
            time=req.tick, priority=1, event_type=req.event_type,
            source=src_eid, target=tgt_eid, payload=req.payload,
            caused_by=[], origin="hypothetical",
        )
        event.event_id = world.graph.create_event(
            event_type=req.event_type, tick=req.tick, severity="",
            source_eid=src_eid or 0, target_eid=tgt_eid,
            origin="hypothetical",
            payload=str(req.payload),
        )
        consequences = world.consequence_engine.cascade(
            event=event, graph=world.graph,
        )
        return {
            "event_id": event.event_id,
            "path_count": len(consequences) if consequences else 0,
            "consequence_map": {
                "immediate": [], "secondary": [], "tertiary": [],
            },
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/analyze",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.get("/simulate")
def legacy_simulate(
    request: Request,
    scenario: str = "baseline",
    ticks: int = 365,
):
    """Pre-Phase-7 endpoint preserved for current dashboard compatibility.
    Creates a throwaway session, blocks on simulate, returns result, deletes
    session. Marked deprecated — future callers should use the session flow."""
    import time
    store = request.app.state.sessions
    registry = request.app.state.jobs
    sess = store.create(f"scenarios/{scenario}.yaml")

    def _run():
        world = sess.get_world()
        world.quiet = True
        world.scenario.duration_ticks = ticks
        world.run()
        return {"scenario": scenario, "ticks": ticks,
                "final_tick": world.stream.now}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/simulate?scenario={scenario}",
        session_id=sess.session_id,
    )
    # Block until done (legacy callers expect synchronous result)
    job = None
    for _ in range(300):
        job = registry.get(job_id)
        if job is None or job.status in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    store.delete(sess.session_id)
    if job is None or job.status != "done":
        err = (job.error or {"message": "unknown"})["message"] if job else "missing"
        return {"error": err}
    return job.result


@router.post("/cache/clear")
def clear_cache(request: Request):
    """Manual vacuum escape hatch. Triggers same cleanup paths the TTL
    threads run: sessions past TTL, jobs past TTL, audit past retention."""
    from aisim.api_server.audit import vacuum_old

    sess_store = request.app.state.sessions
    jobs = request.app.state.jobs
    duck = request.app.state.db
    retention = getattr(request.app.state, "audit_retention_days", 30)

    sess_cleaned = sess_store.gc()
    jobs_cleaned = jobs.gc()
    audit_cleaned = vacuum_old(duck, retention_days=retention)
    return {
        "sessions_cleaned": sess_cleaned,
        "jobs_cleaned": jobs_cleaned,
        "audit_rows_cleaned": audit_cleaned,
    }
