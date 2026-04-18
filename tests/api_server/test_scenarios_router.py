from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def _new_session(client):
    resp = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"})
    assert resp.status_code == 201
    return resp.json()["session_id"]


def test_simulate_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _new_session(client)
    resp = client.post(f"/api/session/{sid}/simulate",
                       json={"duration_ticks": 10})
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_simulate_unknown_session_returns_404(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.post("/api/session/missing/simulate", json={"duration_ticks": 10})
    assert resp.status_code == 404


def test_analyze_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _new_session(client)
    resp = client.post(
        f"/api/session/{sid}/analyze",
        json={"event_type": "sanction_imposed", "source": "usa",
              "target": "china", "tick": 10.0,
              "payload": {"severity": "heavy"}},
    )
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_simulate_warms_world_before_returning(ephemeral_db_path, tmp_path):
    """POST /simulate must warm the session world synchronously so that
    subsequent /state queries don't race on first world-instantiation."""
    from fastapi.testclient import TestClient
    from aisim.api_server.app import create_app

    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    resp = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"})
    assert resp.status_code == 201
    sid = resp.json()["session_id"]

    # World must not be built yet — we only created the session row
    sess = app.state.sessions.get(sid)
    assert sess is not None
    assert sess._world is None, "World should not be built until simulate is called"

    # POST /simulate — endpoint warms the world synchronously before returning
    r = client.post(f"/api/session/{sid}/simulate", json={"duration_ticks": 1})
    assert r.status_code == 202

    # The warming call in the endpoint runs in the request thread, so by the
    # time we get the 202 response the world must already be cached.
    assert sess._world is not None, (
        "sess._world must be populated after POST /simulate returns — "
        "world-warming must happen synchronously in the endpoint, not inside the job"
    )
