from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_scenarios_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/scenarios")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data.get("scenarios", []), list)


def test_nations_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/nations")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data.get("nations", []), list)


def test_rules_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/rules")
    assert resp.status_code == 200


def test_calibration_status_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/calibration/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_confirmed" in data
    assert "total_missed" in data
