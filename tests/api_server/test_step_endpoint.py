from __future__ import annotations
import pytest
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app


def _create_session(client, scenario_path="scenarios/test_cascade_seed.yaml"):
    r = client.post("/api/session", json={"scenario_path": scenario_path})
    assert r.status_code == 201
    return r.json()["session_id"]


def test_step_advances_one_tick(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    sid = _create_session(client)
    r = client.post(f"/api/session/{sid}/step?ticks=1")
    assert r.status_code == 200
    body = r.json()
    assert body["from_tick"] == 0
    assert body["to_tick"] >= 1


def test_step_returns_events(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    sid = _create_session(client)
    r = client.post(f"/api/session/{sid}/step?ticks=2")
    assert r.status_code == 200
    body = r.json()
    assert "events" in body
    # Events may be empty for some scenarios but key must exist and be a list
    assert isinstance(body["events"], list)


def test_step_404_on_unknown_session(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session/does-not-exist/step?ticks=1")
    assert r.status_code == 404


def test_step_ticks_bounds(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    sid = _create_session(client)
    # ticks=0 is out of range
    r = client.post(f"/api/session/{sid}/step?ticks=0")
    assert r.status_code == 422
    # ticks=11 is out of range
    r = client.post(f"/api/session/{sid}/step?ticks=11")
    assert r.status_code == 422
