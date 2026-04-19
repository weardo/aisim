from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.db import db_execute, db_execute_one

router = APIRouter()


@router.get("/audit/log")
def audit_log(
    request: Request,
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
    session_id: str | None = Query(default=None),
    since: str | None = Query(default=None),
):
    duck = request.app.state.db
    where: list[str] = []
    params: list = []
    if session_id:
        where.append("session_id = ?")
        params.append(session_id)
    if since:
        where.append("timestamp >= ?")
        params.append(since)
    sql = (
        "SELECT audit_id, timestamp, session_id, job_id, http_method, path, "
        "status_code, duration_ms, client_addr, request_summary, "
        "response_summary FROM api_audit_log"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    rows = db_execute(duck, sql, params)
    return {"rows": [
        {"audit_id": r[0],
         "timestamp": r[1].isoformat() + "Z" if r[1] else None,
         "session_id": r[2], "job_id": r[3],
         "http_method": r[4], "path": r[5],
         "status_code": int(r[6]), "duration_ms": float(r[7]),
         "client_addr": r[8],
         "request_summary": r[9], "response_summary": r[10]}
        for r in rows
    ], "limit": limit, "offset": offset}


@router.get("/audit/log/{audit_id}")
def audit_row(audit_id: str, request: Request):
    from fastapi.responses import JSONResponse
    duck = request.app.state.db
    row = db_execute_one(
        duck,
        "SELECT audit_id, timestamp, session_id, job_id, http_method, path, "
        "status_code, duration_ms, client_addr, request_summary, "
        "response_summary FROM api_audit_log WHERE audit_id = ?",
        [audit_id],
    )
    if row is None:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "AuditRowNotFound",
                                "message": f"No audit row with id {audit_id}"}},
        )
    return {
        "audit_id": row[0],
        "timestamp": row[1].isoformat() + "Z" if row[1] else None,
        "session_id": row[2], "job_id": row[3],
        "http_method": row[4], "path": row[5],
        "status_code": int(row[6]), "duration_ms": float(row[7]),
        "client_addr": row[8],
        "request_summary": row[9], "response_summary": row[10],
    }


@router.get("/audit/summary")
def audit_summary(request: Request, since: str | None = Query(default=None)):
    duck = request.app.state.db
    where = ""
    params: list = []
    if since:
        where = "WHERE timestamp >= ?"
        params.append(since)
    total = db_execute_one(
        duck,
        f"SELECT COUNT(*) FROM api_audit_log {where}",
        params if params else None,
    )[0]
    errors_sql = (
        f"SELECT COUNT(*) FROM api_audit_log "
        f"{'WHERE' if not where else where + ' AND'} status_code >= 400"
    )
    errors = db_execute_one(duck, errors_sql, params if params else None)[0]
    by_ep = db_execute(
        duck,
        f"SELECT path, COUNT(*), AVG(duration_ms) "
        f"FROM api_audit_log {where} GROUP BY path "
        f"ORDER BY COUNT(*) DESC LIMIT 20",
        params if params else None,
    )
    return {
        "total_requests": int(total),
        "error_count": int(errors),
        "error_rate": (float(errors) / float(total)) if total else 0.0,
        "by_endpoint": [
            {"path": r[0], "count": int(r[1]),
             "avg_duration_ms": float(r[2]) if r[2] is not None else 0.0}
            for r in by_ep
        ],
    }
