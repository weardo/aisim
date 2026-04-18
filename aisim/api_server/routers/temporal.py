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
