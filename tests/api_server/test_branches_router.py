from __future__ import annotations
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app

def _client(db, tmp):
    return TestClient(create_app(db_path=db, branches_root=str(tmp / "branches")))

def test_branches_list_empty_initially(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post("/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    resp = client.get(f"/api/session/{sid}/branches")
    assert resp.status_code == 200
    assert resp.json()["branches"] == []

def test_branch_create_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post("/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    resp = client.post(f"/api/session/{sid}/branch",
        json={"parent_id": "main", "fork_tick": 0.0, "name": "fork1"})
    assert resp.status_code == 202
    assert "job_id" in resp.json()

def test_branch_compare_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post("/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    resp = client.get(f"/api/session/{sid}/branch/compare?a=main&b=main")
    assert resp.status_code == 202
