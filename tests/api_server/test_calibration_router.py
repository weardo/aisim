from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _seed(duck) -> None:
    duck.execute("""
        CREATE TABLE IF NOT EXISTS path_signature_counts (
            path_signature TEXT PRIMARY KEY,
            confirmed INTEGER,
            missed INTEGER
        )
    """)
    duck.execute("DELETE FROM path_signature_counts")
    duck.execute("INSERT INTO path_signature_counts VALUES ('econ:trade:usa', 10, 2)")
    duck.execute("INSERT INTO path_signature_counts VALUES ('mil:alliance:nato', 15, 5)")
    duck.execute("INSERT INTO path_signature_counts VALUES ('rare:sig', 1, 0)")


def test_calibration_signatures_returns_rows(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    _seed(app.state.db)
    client = TestClient(app)
    resp = client.get("/api/calibration/signatures")
    assert resp.status_code == 200
    body = resp.json()
    assert "signatures" in body
    sigs = body["signatures"]
    # Only rows with >= 5 total samples by default
    assert len(sigs) == 2
    first = next(s for s in sigs if s["path_signature"] == "mil:alliance:nato")
    assert first["confirmed"] == 15
    assert first["missed"] == 5
    assert abs(first["accuracy"] - 0.75) < 1e-9


def test_calibration_signatures_respects_min_samples(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    _seed(app.state.db)
    client = TestClient(app)
    resp = client.get("/api/calibration/signatures?min_samples=1")
    assert resp.status_code == 200
    assert len(resp.json()["signatures"]) == 3


def test_calibration_signatures_orders_by_accuracy_desc_nulls_last(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    duck = app.state.db
    duck.execute("""
        CREATE TABLE IF NOT EXISTS path_signature_counts (
            path_signature TEXT PRIMARY KEY,
            confirmed INTEGER,
            missed INTEGER
        )
    """)
    duck.execute("DELETE FROM path_signature_counts")
    duck.execute("INSERT INTO path_signature_counts VALUES ('low:acc', 5, 20)")     # 0.20
    duck.execute("INSERT INTO path_signature_counts VALUES ('high:acc', 18, 2)")    # 0.90
    duck.execute("INSERT INTO path_signature_counts VALUES ('mid:acc', 10, 10)")    # 0.50
    duck.execute("INSERT INTO path_signature_counts VALUES ('no:data', 0, 0)")      # NULL accuracy
    client = TestClient(app)
    resp = client.get("/api/calibration/signatures?min_samples=0")
    assert resp.status_code == 200
    sigs = resp.json()["signatures"]
    assert len(sigs) == 4
    # Verify DESC by accuracy, NULLs last
    accs = [s["accuracy"] for s in sigs]
    assert accs[0] == 0.9
    assert accs[1] == 0.5
    assert accs[2] == 0.2
    assert accs[3] is None
