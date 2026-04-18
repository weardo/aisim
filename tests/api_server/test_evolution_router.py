from __future__ import annotations
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db, branches_root=str(tmp / "branches")))


def test_match_predictions_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post("/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    archive = str(tmp_path / "archive")
    resp = client.post(f"/api/session/{sid}/match-predictions",
        json={"archive_path": archive})
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_recalibrate_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post("/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    archive = str(tmp_path / "archive")
    resp = client.post(f"/api/session/{sid}/recalibrate",
        json={"archive_path": archive, "n_calls": 3, "quick": True})
    assert resp.status_code == 202


def test_ingest_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    archive = str(tmp_path / "archive")
    resp = client.post("/api/ingest", json={"days": 1, "archive_path": archive})
    assert resp.status_code == 202
