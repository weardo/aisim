from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    return TestClient(app)


def test_create_session_returns_id_and_expiry(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"})
    assert resp.status_code == 201
    data = resp.json()
    assert "session_id" in data
    assert "expires_at" in data


def test_list_sessions_includes_created(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    c = client.post("/api/session",
                    json={"scenario_path": "scenarios/baseline.yaml"}).json()
    resp = client.get("/api/sessions")
    assert resp.status_code == 200
    ids = [s["session_id"] for s in resp.json()["sessions"]]
    assert c["session_id"] in ids


def test_get_session_404_on_unknown(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get("/api/session/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "SessionNotFound"


def test_delete_session_removes_it(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    c = client.post("/api/session",
                    json={"scenario_path": "scenarios/baseline.yaml"}).json()
    resp = client.delete(f"/api/session/{c['session_id']}")
    assert resp.status_code == 200
    resp2 = client.get(f"/api/session/{c['session_id']}")
    assert resp2.status_code == 404
