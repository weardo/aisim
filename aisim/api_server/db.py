from __future__ import annotations

import os
import threading
from pathlib import Path

import duckdb


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id VARCHAR PRIMARY KEY,
    scenario_path VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL,
    last_touched_at TIMESTAMP NOT NULL,
    ttl_seconds INTEGER DEFAULT 1800,
    kuzu_dir VARCHAR,
    branch_root VARCHAR
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id VARCHAR PRIMARY KEY,
    session_id VARCHAR,
    status VARCHAR NOT NULL,
    submitted_at TIMESTAMP NOT NULL,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    endpoint VARCHAR NOT NULL,
    request_json VARCHAR,
    result_json VARCHAR,
    error_json VARCHAR,
    progress DOUBLE,
    ttl_seconds INTEGER DEFAULT 3600
);

CREATE TABLE IF NOT EXISTS api_audit_log (
    audit_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    session_id VARCHAR,
    job_id VARCHAR,
    http_method VARCHAR NOT NULL,
    path VARCHAR NOT NULL,
    status_code INTEGER NOT NULL,
    duration_ms DOUBLE NOT NULL,
    client_addr VARCHAR,
    request_summary VARCHAR,
    response_summary VARCHAR
);

CREATE TABLE IF NOT EXISTS session_events (
    event_id   VARCHAR PRIMARY KEY,
    session_id VARCHAR NOT NULL,
    tick       INTEGER NOT NULL,
    event_type VARCHAR NOT NULL,
    payload_json VARCHAR
);
"""

_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON api_audit_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_session   ON api_audit_log(session_id);
CREATE INDEX IF NOT EXISTS idx_jobs_session    ON jobs(session_id);
CREATE INDEX IF NOT EXISTS idx_events_session_tick ON session_events(session_id, tick);
"""


_lock = threading.Lock()


def open_connection(db_path: str) -> duckdb.DuckDBPyConnection:
    """Open (or create) a DuckDB file at db_path. Directory is created
    if absent."""
    parent = os.path.dirname(db_path) or "."
    os.makedirs(parent, exist_ok=True)
    return duckdb.connect(db_path)


def init_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Idempotent schema bootstrap. Safe to call on every server start."""
    with _lock:
        for stmt in _SCHEMA_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(stmt)
        for stmt in _INDEX_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(stmt)
