from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.errors import SessionNotFoundError


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.get("/session/{session_id}/event/{event_id}/consequences",
            status_code=202)
def event_consequences(
    session_id: str, event_id: int, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        result = world.graph._conn.execute(
            "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
            "WHERE e.event_id = $eid "
            "RETURN x.eid, x.name, a.component, a.field, a.impact, "
            "a.confidence, a.horizon, a.hop_depth, a.path_signature",
            {"eid": int(event_id)},
        )
        out = []
        while result.has_next():
            r = result.get_next()
            out.append({
                "entity_eid": int(r[0]), "entity": r[1],
                "component": r[2], "field": r[3],
                "impact": float(r[4]), "confidence": float(r[5]),
                "horizon": r[6], "hop_depth": int(r[7]),
                "path_signature": r[8],
            })
        return {"event_id": event_id, "consequences": out}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/event/{event_id}/consequences",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/event/{event_id}/accuracy", status_code=202)
def event_accuracy(session_id: str, event_id: int, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        result = world.graph._conn.execute(
            "MATCH (p:Prediction) WHERE p.source_event_id = $eid "
            "RETURN p.resolution, COUNT(*)",
            {"eid": int(event_id)},
        )
        counts = {"confirmed": 0, "missed": 0, "pending": 0, "surprise": 0}
        while result.has_next():
            r = result.get_next()
            key = r[0]
            if key in counts:
                counts[key] = int(r[1])
        total = sum(counts.values())
        return {
            "event_id": event_id,
            "predictions_total": total,
            **counts,
            "accuracy": counts["confirmed"] / total if total else 0.0,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/event/{event_id}/accuracy",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/entity/{name}/causal-history",
            status_code=202)
def entity_causal_history(
    session_id: str, name: str, request: Request,
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        try:
            eid = world.registry.id_of(name)
        except Exception:
            return {"entity": name, "events": [], "error": "unknown entity"}
        result = world.graph._conn.execute(
            "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
            "WHERE x.eid = $eid "
            "RETURN e.event_id, e.event_type, e.tick, "
            "a.component, a.field, a.impact, a.confidence "
            "ORDER BY e.tick DESC SKIP $off LIMIT $lim",
            {"eid": int(eid), "off": int(offset), "lim": int(limit)},
        )
        events = []
        while result.has_next():
            r = result.get_next()
            events.append({
                "event_id": int(r[0]), "event_type": r[1], "tick": float(r[2]),
                "component": r[3], "field": r[4],
                "impact": float(r[5]), "confidence": float(r[6]),
            })
        return {"entity": name, "entity_eid": int(eid),
                "events": events, "offset": offset, "limit": limit}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/entity/{name}/causal-history",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get(
    "/session/{session_id}/edge/{src}/{tgt}/{edge_type}/history",
    status_code=202,
)
def edge_history(
    session_id: str, src: str, tgt: str, edge_type: str, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        try:
            src_eid = world.registry.id_of(src)
            tgt_eid = world.registry.id_of(tgt)
        except Exception:
            return {"error": "unknown entity",
                    "src": src, "tgt": tgt, "edge_type": edge_type}
        mutations = world.graph.edge_history(
            int(src_eid), int(tgt_eid), edge_type,
        )
        return {
            "edge": {"source_eid": int(src_eid), "target_eid": int(tgt_eid),
                      "edge_type": edge_type},
            "mutations": mutations,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/edge/{src}/{tgt}/{edge_type}/history",
        session_id=session_id,
    )
    return {"job_id": job_id}
