from __future__ import annotations

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_session_persists_across_restart(ephemeral_db_path, tmp_path):
    branches = str(tmp_path / "branches")

    # First app instance: create session
    app1 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client1 = TestClient(app1)
    resp = client1.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    )
    session_id = resp.json()["session_id"]
    # Simulate shutdown
    app1.state.audit_queue.stop()
    app1.state.jobs.shutdown()
    app1.state.sessions.shutdown()

    # Second app instance: same DB file
    app2 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client2 = TestClient(app2)
    resp2 = client2.get(f"/api/session/{session_id}")
    assert resp2.status_code == 200
    assert resp2.json()["session_id"] == session_id


def test_completed_job_result_survives_restart(ephemeral_db_path, tmp_path):
    branches = str(tmp_path / "branches")

    app1 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    job_id = app1.state.jobs.submit(fn=lambda: {"answer": 7}, endpoint="TEST")
    for _ in range(20):
        if app1.state.jobs.get(job_id).status == "done":
            break
        time.sleep(0.1)
    app1.state.jobs.shutdown()
    app1.state.sessions.shutdown()
    app1.state.audit_queue.stop()

    app2 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client2 = TestClient(app2)
    resp = client2.get(f"/api/job/{job_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "done"
    assert resp.json()["result"] == {"answer": 7}


def test_in_flight_job_becomes_failed_on_restart(ephemeral_db_path, tmp_path):
    import json
    from aisim.api_server.db import init_schema, open_connection

    # Pre-seed DB with a 'running' row (simulates crash)
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    conn.execute(
        "INSERT INTO jobs (job_id, status, submitted_at, endpoint) "
        "VALUES ('stuck', 'running', NOW(), 'POST /test')"
    )
    conn.close()

    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/job/stuck")
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"
    assert resp.json()["error"]["code"] == "ServerRestart"
