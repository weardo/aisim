from __future__ import annotations
from fastapi.testclient import TestClient
from aisim.api_server.app import create_app


def test_legacy_simulate_endpoint_still_works(ephemeral_db_path, tmp_path):
    """Pre-Phase-7 dashboard uses GET /api/simulate?scenario=X&ticks=N."""
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/simulate?scenario=baseline&ticks=5")
    # Accept 200 or 202 (sync wrapper may block or return job)
    assert resp.status_code in (200, 202)


def test_cache_clear_still_works(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.post("/api/cache/clear")
    assert resp.status_code in (200, 204)
