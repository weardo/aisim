from __future__ import annotations

from fastapi import APIRouter, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import AnalyzeEventRequest, SimulateRequest


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.post("/session/{session_id}/simulate", status_code=202)
def simulate(session_id: str, req: SimulateRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        world.quiet = True
        if req.duration_ticks is not None:
            world.scenario.duration_ticks = req.duration_ticks
        world.run()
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
