from __future__ import annotations

import queue
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Awaitable, Callable

import duckdb
from starlette.middleware.base import BaseHTTPMiddleware

from aisim.api_server.db import db_execute, db_execute_one
from starlette.requests import Request
from starlette.responses import Response


AUDIT_BODY_MAX_BYTES = 2048
EXCLUDED_PATH_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/api/audit", "/health")

_SESSION_ID_RE = re.compile(r"/api/session/([A-Za-z0-9_-]+)")


def _extract_session_id(path: str) -> str | None:
    m = _SESSION_ID_RE.search(path)
    return m.group(1) if m else None


def _truncate(s: str | bytes | None, limit: int = AUDIT_BODY_MAX_BYTES) -> str | None:
    if s is None:
        return None
    if isinstance(s, bytes):
        s = s.decode("utf-8", errors="replace")
    return s[:limit] if len(s) > limit else s


class AuditQueue:
    """Background flusher that batches audit writes to DuckDB every
    `flush_interval` seconds."""

    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        flush_interval: float = 2.0,
    ) -> None:
        self._conn = conn
        self._interval = flush_interval
        self._queue: queue.Queue[dict] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def put(self, row: dict) -> None:
        self._queue.put(row)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.flush_now()
            self._stop.wait(self._interval)

    def flush_now(self) -> int:
        rows: list[dict] = []
        while not self._queue.empty():
            try:
                rows.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if not rows:
            return 0
        with self._lock:
            for r in rows:
                db_execute(
                    self._conn,
                    "INSERT INTO api_audit_log "
                    "(audit_id, timestamp, session_id, job_id, http_method, "
                    "path, status_code, duration_ms, client_addr, "
                    "request_summary, response_summary) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [r["audit_id"], r["timestamp"], r.get("session_id"),
                     r.get("job_id"), r["http_method"], r["path"],
                     r["status_code"], r["duration_ms"],
                     r.get("client_addr"),
                     r.get("request_summary"), r.get("response_summary")],
                )
        return len(rows)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self.flush_now()


class AuditMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, queue: AuditQueue) -> None:
        super().__init__(app)
        self._queue = queue

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if any(path.startswith(p) for p in EXCLUDED_PATH_PREFIXES):
            return await call_next(request)

        start = time.time()
        client_addr = request.client.host if request.client else None
        req_body: bytes | None = None
        try:
            req_body = await request.body()
        except Exception:
            pass

        status_code = 500
        response: Response | None = None
        caught_exc: Exception | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as exc:
            caught_exc = exc

        duration_ms = (time.time() - start) * 1000.0
        audit_row = {
            "audit_id": uuid.uuid4().hex,
            "timestamp": datetime.utcnow(),
            "session_id": _extract_session_id(path),
            "job_id": None,
            "http_method": request.method,
            "path": path,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "client_addr": client_addr,
            "request_summary": _truncate(req_body),
            "response_summary": None,
        }
        self._queue.put(audit_row)

        if caught_exc is not None:
            raise caught_exc
        return response


def vacuum_old(
    conn: duckdb.DuckDBPyConnection,
    retention_days: int = 30,
) -> int:
    """Drop audit rows older than retention_days. Returns count deleted."""
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    before = db_execute_one(conn, "SELECT COUNT(*) FROM api_audit_log")[0]
    db_execute(
        conn,
        "DELETE FROM api_audit_log WHERE timestamp < ?",
        [cutoff],
    )
    after = db_execute_one(conn, "SELECT COUNT(*) FROM api_audit_log")[0]
    return int(before) - int(after)
