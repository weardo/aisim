from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def test_timeline_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    resp = client.get(f"/api/session/{sid}/timeline/0")
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_timeline_unknown_session_404(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get("/api/session/x/timeline/0")
    assert resp.status_code == 404
