from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aisim.api_server.audit import AuditMiddleware, AuditQueue, vacuum_old
from aisim.api_server.db import init_schema, open_connection


@pytest.fixture
def audited_app(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    queue = AuditQueue(conn, flush_interval=0.1)
    app = FastAPI()
    app.add_middleware(AuditMiddleware, queue=queue)

    @app.get("/api/ping")
    def ping():
        return {"pong": True}

    @app.get("/api/boom")
    def boom():
        raise ValueError("synthetic")

    @app.get("/docs")
    def docs():
        return {"doc": "skip"}

    queue.start()
    yield app, conn, queue
    queue.stop()


def test_middleware_records_successful_request(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app)
    resp = client.get("/api/ping")
    assert resp.status_code == 200
    queue.flush_now()
    rows = conn.execute(
        "SELECT http_method, path, status_code FROM api_audit_log "
        "WHERE path = '/api/ping'"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "GET"
    assert rows[0][2] == 200


def test_middleware_excludes_docs_path(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app)
    client.get("/docs")
    queue.flush_now()
    rows = conn.execute(
        "SELECT COUNT(*) FROM api_audit_log WHERE path = '/docs'"
    ).fetchone()
    assert rows[0] == 0


def test_middleware_records_errors(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app, raise_server_exceptions=False)
    client.get("/api/boom")
    queue.flush_now()
    rows = conn.execute(
        "SELECT status_code FROM api_audit_log WHERE path = '/api/boom'"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == 500


def test_vacuum_drops_old_rows(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    conn.execute(
        "INSERT INTO api_audit_log "
        "(audit_id, timestamp, http_method, path, status_code, duration_ms) "
        "VALUES ('old1', NOW() - INTERVAL 40 DAY, 'GET', '/x', 200, 1.0)"
    )
    conn.execute(
        "INSERT INTO api_audit_log "
        "(audit_id, timestamp, http_method, path, status_code, duration_ms) "
        "VALUES ('new1', NOW(), 'GET', '/y', 200, 1.0)"
    )
    deleted = vacuum_old(conn, retention_days=30)
    remaining = conn.execute(
        "SELECT audit_id FROM api_audit_log"
    ).fetchall()
    assert {r[0] for r in remaining} == {"new1"}
    assert deleted == 1
