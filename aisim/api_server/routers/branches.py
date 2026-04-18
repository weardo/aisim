from __future__ import annotations
from fastapi import APIRouter, Query, Request
from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import BranchCreateRequest

router = APIRouter()

def _require_session(request, session_id):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.get("/session/{session_id}/branches")
def list_branches(session_id: str, request: Request):
    sess = _require_session(request, session_id)
    bm = sess.get_branch_manager()
    summaries = bm.list_branches()
    return {"branches": [
        {"id": s.id, "name": s.name, "parent_id": s.parent_id,
         "fork_tick": s.fork_tick, "last_tick": s.last_tick,
         "created_at": s.created_at, "kind": s.kind}
        for s in summaries
    ]}


@router.post("/session/{session_id}/branch", status_code=202)
def create_branch(session_id: str, req: BranchCreateRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        bm = sess.get_branch_manager()
        branch = bm.create_branch(
            parent_id=req.parent_id, fork_tick=req.fork_tick,
            name=req.name, scenario_overrides=req.scenario_overrides,
        )
        return {
            "id": branch.id, "name": branch.name, "parent_id": branch.parent_id,
            "fork_tick": branch.fork_tick, "last_tick": branch.last_tick,
            "created_at": branch.created_at, "kind": branch.kind,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/branch",
        session_id=session_id, request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/branch/compare", status_code=202)
def compare_branches(
    session_id: str, request: Request,
    a: str = Query(...), b: str = Query(...),
    tick: float | None = Query(default=None),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        bm = sess.get_branch_manager()
        diff = bm.compare_branches(a, b, tick=tick)
        return {
            "divergence_tick": diff.divergence_tick,
            "compared_at_tick": diff.compared_at_tick,
            "entity_diffs": [
                {"eid": d.eid, "component": d.component, "field": d.field,
                 "value_a": d.value_a, "value_b": d.value_b, "delta": d.delta}
                for d in diff.entity_diffs
            ],
            "edge_diffs": [
                {"edge_type": d.edge_type,
                 "source_eid": d.source_eid, "target_eid": d.target_eid,
                 "field": d.field,
                 "value_a": d.value_a, "value_b": d.value_b}
                for d in diff.edge_diffs
            ],
            "event_count_a": diff.event_count_a,
            "event_count_b": diff.event_count_b,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/branch/compare",
        session_id=session_id,
    )
    return {"job_id": job_id}
