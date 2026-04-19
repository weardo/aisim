from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from aisim.api_server.db import db_execute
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
    # Evict all cached state snapshots for this session so stale data is
    # not served if the session_id is ever reused.
    request.app.state.state_cache.invalidate_session(session_id)
    return {"deleted": True, "session_id": session_id}


@router.get("/sessions/{session_id}/events")
def get_events_range(
    session_id: str,
    request: Request,
    from_tick: int = Query(0, ge=0),
    to_tick: int = Query(..., ge=0),
):
    """Return events for a session within the tick window [from_tick, to_tick].

    Used by the TimelineView swimlane to fetch a windowed event stream.
    Returns 422 if to_tick < from_tick.
    """
    if to_tick < from_tick:
        raise HTTPException(
            status_code=422,
            detail="to_tick must be >= from_tick",
        )
    duck = request.app.state.db
    rows = db_execute(
        duck,
        "SELECT tick, event_id, event_type, payload_json "
        "FROM session_events "
        "WHERE session_id = ? AND tick BETWEEN ? AND ? "
        "ORDER BY tick, event_id",
        [session_id, from_tick, to_tick],
    )
    return {
        "events": [
            {
                "tick": int(r[0]),
                "event_id": r[1],
                "event_type": r[2],
                "payload": r[3],
            }
            for r in rows
        ]
    }
