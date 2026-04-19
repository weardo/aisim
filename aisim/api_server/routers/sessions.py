from __future__ import annotations

import json
import os
import uuid

import yaml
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


def _start_date_from_gdelt(gdelt_range):
    return gdelt_range.start if gdelt_range else None


def _event_to_yaml(e):
    out = {"tick": e.tick, "type": e.type}
    if e.source:
        out["source"] = e.source
    if e.target:
        out["target"] = e.target
    if e.payload:
        out["payload"] = e.payload
    return out


@router.post("/session", status_code=201)
def create_session(req: CreateSessionRequest, request: Request):
    store = request.app.state.sessions

    # Shortcut: load from scenario file
    if req.scenario_path:
        sess = store.create(req.scenario_path)
        return _to_response(sess)

    # Composed: build an in-memory scenario
    if not req.base_data or req.duration_ticks is None:
        raise HTTPException(
            status_code=422,
            detail="either scenario_path OR (base_data + duration_ticks) must be provided",
        )

    tmp_dir = os.path.join("scenarios", "_tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    tmp_name = f"_session_{uuid.uuid4().hex[:8]}.yaml"
    tmp_path = os.path.join(tmp_dir, tmp_name)

    scenario_yaml = {
        "name": req.name or "Custom session",
        "start_date": _start_date_from_gdelt(req.gdelt_range) or "2026-01-01",
        "duration_ticks": req.duration_ticks,
        "base_data": req.base_data,
        "events": [_event_to_yaml(e) for e in req.events],
    }
    if req.gdelt_range:
        scenario_yaml["event_database"] = (
            f"data/gdelt/{req.gdelt_range.start}_{req.gdelt_range.end}"
        )

    try:
        with open(tmp_path, "w") as f:
            yaml.safe_dump(scenario_yaml, f, sort_keys=False)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to write temporary scenario file: {exc}",
        ) from exc

    sess = store.create(tmp_path)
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
        "SELECT tick, event_id, event_type, source_eid, target_eid, origin, payload_json "
        "FROM session_events "
        "WHERE session_id = ? AND tick BETWEEN ? AND ? "
        "ORDER BY tick, event_id",
        [session_id, from_tick, to_tick],
    )

    # Resolve entity names from session's registry if available
    store = request.app.state.sessions
    sess = store.get(session_id)
    id_to_name: dict[int, str] = {}
    if sess is not None and sess._world is not None:
        id_to_name = getattr(sess._world.registry, "_id_to_name", {}) or {}

    events = []
    for r in rows:
        tick, event_id, event_type, source_eid, target_eid, origin, payload_json = r
        try:
            payload = json.loads(payload_json) if payload_json else {}
        except Exception:
            payload = {"_raw": payload_json}
        src_name = id_to_name.get(int(source_eid)) if source_eid is not None else None
        tgt_name = id_to_name.get(int(target_eid)) if target_eid is not None else None
        # Prefer payload-embedded names when registry isn't rehydrated
        if isinstance(payload, dict):
            src_name = src_name or payload.get("source_name")
            tgt_name = tgt_name or payload.get("target_name")
        events.append({
            "tick": int(tick),
            "event_id": event_id,
            "event_type": event_type,
            "source_eid": int(source_eid) if source_eid is not None else None,
            "target_eid": int(target_eid) if target_eid is not None else None,
            "source_name": src_name,
            "target_name": tgt_name,
            "origin": origin,
            "payload": payload,
        })
    return {"events": events}
