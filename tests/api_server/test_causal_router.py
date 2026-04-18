from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def _session(client):
    return client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]


def test_event_consequences_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/event/0/consequences")
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_entity_causal_history_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/entity/usa/causal-history")
    assert resp.status_code == 202


def test_edge_history_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/edge/usa/china/TRADES_WITH/history")
    assert resp.status_code == 202
