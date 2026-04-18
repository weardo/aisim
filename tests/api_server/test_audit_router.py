from __future__ import annotations
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app


def test_audit_log_starts_empty(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/audit/log?limit=10")
    assert resp.status_code == 200
    assert resp.json()["rows"] == []


def test_audit_summary_empty(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/audit/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_requests"] == 0
    assert data["by_endpoint"] == []


def test_audit_log_captures_after_requests(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    client.get("/api/scenarios")
    client.get("/api/nations")
    app.state.audit_queue.flush_now()
    resp = client.get("/api/audit/log?limit=10")
    assert resp.status_code == 200
    paths = [r["path"] for r in resp.json()["rows"]]
    assert "/api/scenarios" in paths
    assert "/api/nations" in paths
