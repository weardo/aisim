from __future__ import annotations

"""Tests for GET /session/{id}/state?tick=N (sync snapshot endpoint)."""

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(ephemeral_db_path, tmp_path) -> TestClient:
    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )
    return TestClient(app)


def _wait_job(client: TestClient, job_id: str, timeout: int = 60) -> dict:
    """Poll the job endpoint until done/failed, or raise on timeout."""
    for _ in range(timeout * 4):
        resp = client.get(f"/api/job/{job_id}")
        data = resp.json()
        if data["status"] in ("done", "failed", "cancelled"):
            return data
        time.sleep(0.25)
    raise AssertionError(f"Job {job_id} did not complete within {timeout}s")


# ---------------------------------------------------------------------------
# Happy path: tick=0 snapshot right after world init
# ---------------------------------------------------------------------------

def test_state_at_tick0_returns_valid_snapshot(ephemeral_db_path, tmp_path):
    """Create a session and query state at tick=0.

    World.__init__ always writes a tick-0 checkpoint (components + edges), so
    the response should be a valid Snapshot with a non-empty entities list even
    before any simulate call.
    """
    client = _client(ephemeral_db_path, tmp_path)

    # Create session
    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]

    # Trigger world hydration synchronously via the state endpoint at tick=0.
    # World.__init__ writes the tick-0 checkpoint before the endpoint returns.
    resp = client.get(f"/api/session/{sid}/state?tick=0")
    assert resp.status_code == 200

    data = resp.json()

    # Required top-level keys
    assert data["session_id"] == sid
    assert data["tick"] == 0
    assert "branch_id" in data
    assert "entities" in data
    assert "relationships" in data

    # No error field on success (or error is absent / None)
    assert "error" not in data or data.get("error") is None

    # Entities should be non-empty — baseline scenario loads nation entities
    assert isinstance(data["entities"], list)
    assert len(data["entities"]) > 0, (
        "Expected at least one entity from baseline scenario at tick=0"
    )

    # Each entity must have the required Snapshot fields
    for entity in data["entities"]:
        assert "id" in entity, f"Missing 'id' in entity: {entity}"
        assert "name" in entity, f"Missing 'name' in entity: {entity}"
        assert "type" in entity, f"Missing 'type' in entity: {entity}"
        assert "domain" in entity, f"Missing 'domain' in entity: {entity}"
        assert "components" in entity, f"Missing 'components' in entity: {entity}"
        assert isinstance(entity["components"], dict)

    # relationships may be empty at tick=0 (no mutations yet) but must be a list
    assert isinstance(data["relationships"], list)
    for rel in data["relationships"]:
        assert "source" in rel
        assert "target" in rel
        assert "type" in rel
        assert "strength" in rel


# ---------------------------------------------------------------------------
# Happy path with simulate: verify entities have component data after ticks
# ---------------------------------------------------------------------------

def test_state_after_simulate_has_component_data(ephemeral_db_path, tmp_path):
    """After a short simulation run, state at tick ≤ duration should include
    component fields (not empty dicts).  Verifies that the components parquet
    is written and read back correctly.
    """
    client = _client(ephemeral_db_path, tmp_path)

    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]

    # Run 35 ticks — enough to trigger the first non-zero checkpoint at tick=30
    sim_job = client.post(
        f"/api/session/{sid}/simulate", json={"duration_ticks": 35}
    ).json()
    result = _wait_job(client, sim_job["job_id"])
    assert result["status"] == "done", f"Simulate failed: {result}"

    # Query state at tick=30 (should land on the tick-30 checkpoint)
    resp = client.get(f"/api/session/{sid}/state?tick=30")
    assert resp.status_code == 200

    data = resp.json()
    assert data["session_id"] == sid
    assert data["tick"] == 30
    assert "error" not in data or data.get("error") is None

    assert isinstance(data["entities"], list)
    assert len(data["entities"]) > 0

    # At least some entities should have non-empty component dicts
    entities_with_components = [
        e for e in data["entities"] if e.get("components")
    ]
    assert len(entities_with_components) > 0, (
        "Expected some entities to have component data after 35 ticks"
    )


# ---------------------------------------------------------------------------
# 404 on unknown session
# ---------------------------------------------------------------------------

def test_state_unknown_session_returns_404(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get("/api/session/does-not-exist/state?tick=0")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "SessionNotFound"


# ---------------------------------------------------------------------------
# Graceful degradation: tick beyond any checkpoint returns empty-but-valid shape
# ---------------------------------------------------------------------------

def test_state_beyond_checkpoint_returns_empty_snapshot(ephemeral_db_path, tmp_path):
    """Querying a very large tick (no checkpoint nearby) should still return
    a valid Snapshot shape with empty entities/relationships, not a 500.

    The endpoint catches all internal errors and returns the graceful fallback
    dict.  If no error occurs (e.g. registry still provides entity names),
    the response is still a valid Snapshot — we just check the shape is right.
    """
    client = _client(ephemeral_db_path, tmp_path)

    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]

    # Trigger world init at tick=0 first so the session is live
    client.get(f"/api/session/{sid}/state?tick=0")

    # Now query an unrealistically large tick — no checkpoint exists for it
    resp = client.get(f"/api/session/{sid}/state?tick=999999")
    assert resp.status_code == 200

    data = resp.json()
    assert data["session_id"] == sid
    assert data["tick"] == 999999
    assert "entities" in data
    assert "relationships" in data
    assert isinstance(data["entities"], list)
    assert isinstance(data["relationships"], list)


# ---------------------------------------------------------------------------
# Query parameter validation: tick must be >= 0
# ---------------------------------------------------------------------------

def test_state_negative_tick_returns_422(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)

    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    sid = sess_resp.json()["session_id"]

    resp = client.get(f"/api/session/{sid}/state?tick=-1")
    assert resp.status_code == 422
