from __future__ import annotations

from fastapi import APIRouter, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import CreateSessionRequest


router = APIRouter()


def _to_response(sess) -> dict:
    return {
        "session_id": sess.session_id,
        "scenario": sess.scenario,
        "scenario_path": sess.scenario_path,
        "created_at": sess.created_at.isoformat() + "Z",
        "last_touched_at": sess.last_touched_at.isoformat() + "Z",
        "expires_at": sess.expires_at.isoformat() + "Z",
        "branch_count": 0,
        "world_rehydrated": sess._world is not None,
    }


@router.post("/session", status_code=201)
def create_session(req: CreateSessionRequest, request: Request):
    store = request.app.state.sessions
    sess = store.create(req.scenario_path)
    return _to_response(sess)


@router.get("/sessions")
def list_sessions(request: Request):
    store = request.app.state.sessions
    return {"sessions": [_to_response(s) for s in store.list()]}


@router.get("/session/{session_id}")
def get_session(session_id: str, request: Request):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return _to_response(sess)


@router.delete("/session/{session_id}")
def delete_session(session_id: str, request: Request):
    store = request.app.state.sessions
    if store.get(session_id) is None:
        raise SessionNotFoundError(session_id)
    store.delete(session_id)
    return {"deleted": True, "session_id": session_id}
