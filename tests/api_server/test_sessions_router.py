from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _wait_job(client, job_id, timeout=60):
    """Poll /api/job/{job_id} until the job reaches a terminal state."""
    for _ in range(timeout * 4):
        resp = client.get(f"/api/job/{job_id}")
        data = resp.json()
        if data["status"] in ("done", "failed", "cancelled"):
            return data
        time.sleep(0.25)
    raise AssertionError(f"Job {job_id} did not complete within {timeout}s")


def _client(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    return TestClient(app)


def _seed_events(duck, session_id: str, ticks_and_types: list[tuple[int, str]]) -> None:
    """Insert dummy rows into session_events for endpoint testing."""
    duck.execute("""
        CREATE TABLE IF NOT EXISTS session_events (
            event_id   VARCHAR NOT NULL,
            session_id VARCHAR NOT NULL,
            tick       INTEGER NOT NULL,
            event_type VARCHAR NOT NULL,
            source_eid INTEGER,
            target_eid INTEGER,
            origin     VARCHAR,
            payload_json VARCHAR,
            PRIMARY KEY (session_id, event_id)
        )
    """)
    for tick, event_type in ticks_and_types:
        duck.execute(
            "INSERT INTO session_events "
            "(event_id, session_id, tick, event_type, source_eid, target_eid, origin, payload_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [uuid.uuid4().hex, session_id, tick, event_type, None, None, None, "{}"],
        )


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


def test_events_range_returns_windowed_events(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    # Create a session so session_id is valid
    client = TestClient(app)
    sid = client.post("/api/session",
                      json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    # Seed events spanning ticks 1..30
    _seed_events(app.state.db, sid, [
        (5, "trade_shock"), (10, "election"), (15, "crisis"),
        (20, "recovery"), (25, "summit"), (30, "ceasefire"),
    ])
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=10&to_tick=20")
    assert resp.status_code == 200
    events = resp.json()["events"]
    # Only ticks 10..20 should be returned
    assert len(events) == 3
    assert all(10 <= e["tick"] <= 20 for e in events)
    # Response shape must include required keys (including new enriched fields)
    for e in events:
        assert "tick" in e
        assert "event_id" in e
        assert "event_type" in e
        assert "payload" in e
        assert isinstance(e["payload"], dict), "payload must be a dict, not a raw string"
        assert "source_eid" in e
        assert "target_eid" in e
        assert "source_name" in e
        assert "target_name" in e
        assert "origin" in e


def test_events_range_filters_by_session_id(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    sid1 = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    sid2 = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    _seed_events(app.state.db, sid1, [(10, "event_a"), (15, "event_b")])
    _seed_events(app.state.db, sid2, [(10, "event_x"), (15, "event_y")])
    resp = client.get(f"/api/sessions/{sid1}/events?from_tick=0&to_tick=20")
    assert resp.status_code == 200
    events = resp.json()["events"]
    # Should only return sid1's events, not sid2's
    assert len(events) == 2
    assert all(e["event_type"] in ("event_a", "event_b") for e in events)


def test_events_range_empty_window_returns_empty_list(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    sid = client.post("/api/session",
                      json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    _seed_events(app.state.db, sid, [(5, "trade_shock"), (10, "election")])
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=50&to_tick=100")
    assert resp.status_code == 200
    assert resp.json()["events"] == []


def test_events_range_invalid_window_returns_422(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    sid = client.post("/api/session",
                      json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=50&to_tick=10")
    assert resp.status_code == 422


def test_events_range_missing_to_tick_returns_422(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    sid = client.post("/api/session",
                      json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=0")
    assert resp.status_code == 422


def test_simulate_persists_events_to_session_events(ephemeral_db_path, tmp_path):
    """E2E: simulate writes SimEvent rows into session_events so TimelineView has dots.

    Uses test_cascade_seed.yaml which places a sanction_imposed event at tick 1
    so the 5-tick run is guaranteed to produce at least one Kuzu-ID-bearing row.
    """
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    # 1. Create session with a scenario that has an event at tick 1
    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/test_cascade_seed.yaml"},
    ).json()["session_id"]

    # 2. Run simulation for 5 ticks (event is at tick 1)
    job_resp = client.post(
        f"/api/session/{sid}/simulate", json={"duration_ticks": 5},
    )
    assert job_resp.status_code == 202
    job_id = job_resp.json()["job_id"]

    # 3. Poll until done
    result = _wait_job(client, job_id)
    assert result["status"] == "done", f"Simulation failed: {result.get('error')}"

    # 4. Fetch events for the full tick window
    events_resp = client.get(f"/api/sessions/{sid}/events?from_tick=0&to_tick=5")
    assert events_resp.status_code == 200
    events = events_resp.json()["events"]

    # 5. At least 1 event row must have been written (the tick-1 sanction_imposed)
    assert len(events) > 0, (
        "Expected at least 1 event row in session_events after a 5-tick simulation "
        "with an event at tick 1, but got 0.  "
        "Check that the _event_sink fires after graph.create_event() assigns event_id."
    )

    # Verify response shape (enriched)
    for e in events:
        assert "tick" in e
        assert "event_id" in e
        assert "event_type" in e
        assert "payload" in e
        assert isinstance(e["payload"], dict), "payload must be a dict, not a raw string"
        assert "source_eid" in e
        assert "target_eid" in e
        assert "source_name" in e
        assert "target_name" in e
        assert "origin" in e


def test_persisted_events_have_numeric_or_synthetic_ids(ephemeral_db_path, tmp_path):
    """Persisted events must have either a numeric event_id (from graph.create_event,
    cascade-lookupable) or a synthetic: prefix (from scheduled events, not cascade-lookupable).
    Both are valid — synthetic IDs allow the Timeline to show all events."""
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/test_cascade_seed.yaml"},
    ).json()["session_id"]

    job_id = client.post(
        f"/api/session/{sid}/simulate", json={"duration_ticks": 5},
    ).json()["job_id"]

    result = _wait_job(client, job_id)
    assert result["status"] == "done", f"Simulation failed: {result.get('error')}"

    events_resp = client.get(f"/api/sessions/{sid}/events?from_tick=0&to_tick=50")
    assert events_resp.status_code == 200
    events = events_resp.json()["events"]

    for ev in events:
        # Every persisted event must have either:
        # 1. A numeric event_id (str(int)) from Kuzu — cascade-lookupable, or
        # 2. A synthetic: prefix for heartbeat/scheduled events
        eid = ev["event_id"]
        assert isinstance(eid, str), f"event_id {eid!r} is not a string"
        is_numeric = eid.lstrip("-").isdigit()
        is_synthetic = eid.startswith("synthetic:")
        assert is_numeric or is_synthetic, (
            f"event_id {eid!r} is neither numeric nor synthetic: — "
            f"must be str(int) or start with 'synthetic:'"
        )


def test_consequences_returns_cascade_for_persisted_event(ephemeral_db_path, tmp_path):
    """End-to-end: numeric (Kuzu-ID) events persisted by simulate must be look-up-able
    by the consequences endpoint without the 'cascade unavailable' error note.
    Synthetic-ID events (heartbeats) gracefully return empty cascade."""
    import pytest
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/test_cascade_seed.yaml"},
    ).json()["session_id"]

    job_id = client.post(
        f"/api/session/{sid}/simulate", json={"duration_ticks": 5},
    ).json()["job_id"]

    result = _wait_job(client, job_id)
    assert result["status"] == "done", f"Simulation failed: {result.get('error')}"

    events_resp = client.get(f"/api/sessions/{sid}/events?from_tick=0&to_tick=50")
    events = events_resp.json()["events"]
    if not events:
        pytest.skip("No events emitted by test scenario")

    # Filter for numeric (cascade-eligible) events
    numeric_events = [e for e in events if e["event_id"].lstrip("-").isdigit()]
    if not numeric_events:
        pytest.skip("No cascade-eligible (numeric ID) events emitted")

    ev = numeric_events[0]
    eid = ev["event_id"]
    tick = ev["tick"]

    r = client.get(
        f"/api/sessions/{sid}/consequences?event_id={eid}&tick={tick}"
    )
    assert r.status_code == 200
    body = r.json()
    assert "nodes" in body
    assert "edges" in body
