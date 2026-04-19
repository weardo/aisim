from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_session_create_via_scenario_path(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session", json={"scenario_path": "scenarios/baseline.yaml"})
    assert r.status_code == 201
    assert r.json()["scenario_path"] == "scenarios/baseline.yaml"


def test_session_create_composed(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session", json={
        "base_data": "data/world_2026",
        "duration_ticks": 10,
        "name": "test",
        "events": [
            {
                "tick": 1,
                "type": "sanction_imposed",
                "source": "usa",
                "target": "russia",
                "payload": {"severity": "high"},
            },
        ],
    })
    assert r.status_code == 201
    body = r.json()
    assert body["session_id"]
    # Verify the temp scenario file was written
    assert os.path.exists(body["scenario_path"])


def test_session_create_composed_with_gdelt_range(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session", json={
        "base_data": "data/world_2026",
        "duration_ticks": 20,
        "gdelt_range": {"start": "2020-01-01", "end": "2022-12-31"},
        "events": [],
    })
    assert r.status_code == 201
    body = r.json()
    assert body["session_id"]
    assert os.path.exists(body["scenario_path"])
    # Verify the written YAML contains start_date and event_database
    import yaml
    with open(body["scenario_path"]) as f:
        data = yaml.safe_load(f)
    assert data["start_date"] == "2020-01-01"
    assert "event_database" in data


def test_session_create_composed_requires_base_data(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session", json={"duration_ticks": 10})
    assert r.status_code == 422


def test_session_create_composed_requires_duration_ticks(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/session", json={"base_data": "data/world_2026"})
    assert r.status_code == 422


def test_base_data_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.get("/api/base-data")
    assert r.status_code == 200
    bd = r.json()["base_data"]
    assert isinstance(bd, list)
    assert any(b["name"] == "world_2026" for b in bd)


def test_base_data_entry_shape(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.get("/api/base-data")
    assert r.status_code == 200
    bd = r.json()["base_data"]
    world = next(b for b in bd if b["name"] == "world_2026")
    assert "path" in world
    assert "name" in world
    assert "description" in world
    assert "has_gdelt" in world
    assert "entity_count" in world
    assert world["path"] == "data/world_2026"


def test_save_scenario(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    fname = f"_test_{uuid.uuid4().hex[:6]}.yaml"
    scenario_path = os.path.join("scenarios", fname)
    try:
        r = client.post("/api/scenario", json={
            "filename": fname,
            "base_data": "data/world_2026",
            "duration_ticks": 5,
            "events": [
                {"tick": 1, "type": "sanction_imposed", "source": "usa", "target": "china"},
            ],
        })
        assert r.status_code == 201
        body = r.json()
        assert body["path"] == f"scenarios/{fname}"
        assert body["name"] == fname.rsplit(".", 1)[0]
        assert os.path.exists(scenario_path)
    finally:
        try:
            os.remove(scenario_path)
        except FileNotFoundError:
            pass


def test_save_scenario_with_gdelt_range(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    fname = f"_test_{uuid.uuid4().hex[:6]}.yaml"
    scenario_path = os.path.join("scenarios", fname)
    try:
        r = client.post("/api/scenario", json={
            "filename": fname,
            "base_data": "data/world_2026",
            "duration_ticks": 10,
            "name": "Custom Replay",
            "gdelt_range": {"start": "2021-01-01", "end": "2021-12-31"},
            "events": [],
        })
        assert r.status_code == 201
        import yaml
        with open(scenario_path) as f:
            data = yaml.safe_load(f)
        assert data["name"] == "Custom Replay"
        assert data["start_date"] == "2021-01-01"
        assert data["event_database"] == "data/gdelt/2021-01-01_2021-12-31"
        assert data["duration_ticks"] == 10
    finally:
        try:
            os.remove(scenario_path)
        except FileNotFoundError:
            pass


def test_save_scenario_conflict(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    fname = f"_test_{uuid.uuid4().hex[:6]}.yaml"
    scenario_path = os.path.join("scenarios", fname)
    body = {"filename": fname, "base_data": "data/world_2026", "duration_ticks": 5}
    try:
        r1 = client.post("/api/scenario", json=body)
        assert r1.status_code == 201
        r2 = client.post("/api/scenario", json=body)
        assert r2.status_code == 409
    finally:
        try:
            os.remove(scenario_path)
        except FileNotFoundError:
            pass


def test_save_scenario_invalid_filename(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    r = client.post("/api/scenario", json={
        "filename": "../../etc/passwd",
        "base_data": "data/world_2026",
        "duration_ticks": 5,
    })
    assert r.status_code == 422


def test_save_scenario_auto_adds_yaml_extension(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    base = f"_test_{uuid.uuid4().hex[:6]}"
    scenario_path = os.path.join("scenarios", base + ".yaml")
    try:
        r = client.post("/api/scenario", json={
            "filename": base,  # no .yaml extension
            "base_data": "data/world_2026",
            "duration_ticks": 5,
        })
        assert r.status_code == 201
        assert r.json()["path"] == f"scenarios/{base}.yaml"
        assert os.path.exists(scenario_path)
    finally:
        try:
            os.remove(scenario_path)
        except FileNotFoundError:
            pass


def test_saved_scenario_appears_in_list(ephemeral_db_path, tmp_path):
    """A saved scenario must appear in GET /api/scenarios listing."""
    app = create_app(db_path=ephemeral_db_path, branches_root=str(tmp_path / "b"))
    client = TestClient(app)
    fname = f"_test_{uuid.uuid4().hex[:6]}.yaml"
    stem = fname.rsplit(".", 1)[0]
    scenario_path = os.path.join("scenarios", fname)
    try:
        r = client.post("/api/scenario", json={
            "filename": fname,
            "base_data": "data/world_2026",
            "duration_ticks": 5,
        })
        assert r.status_code == 201
        list_r = client.get("/api/scenarios")
        assert list_r.status_code == 200
        assert stem in list_r.json()["scenarios"]
    finally:
        try:
            os.remove(scenario_path)
        except FileNotFoundError:
            pass
