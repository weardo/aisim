from __future__ import annotations

"""Tests for GET /api/sessions/{session_id}/consequences

Architecture notes (discovered during implementation):
- app.state.sessions is a SessionStore; .get(sid) returns a Session or None.
- Session.get_world() lazily rehydrates a World; not available in pure unit
  tests without a real scenario on disk.
- ConsequenceEngine.cascade() writes to Kuzu and returns None — it is not a
  query function.  The endpoint reads AFFECTS edges from Kuzu when a live
  World is available; otherwise it degrades gracefully.
- Cascade data is tested here via mocking: we verify routing, serialisation,
  session-404, and event-404 without needing a real World or Kuzu instance.
"""

import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _client(ephemeral_db_path, tmp_path):
    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )
    return TestClient(app)


def _app(ephemeral_db_path, tmp_path):
    return create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )


def _create_session(client) -> str:
    resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert resp.status_code == 201
    return resp.json()["session_id"]


def _seed_event(duck, session_id: str, event_id: str, tick: int = 5,
                event_type: str = "trade_shock") -> str:
    duck.execute(
        "INSERT INTO session_events (event_id, session_id, tick, event_type, payload_json) "
        "VALUES (?, ?, ?, ?, ?)",
        [event_id, session_id, tick, event_type, "{}"],
    )
    return event_id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestConsequencesShape:
    """Verify response shape when cascade data is served from a mocked World."""

    def test_returns_nodes_and_edges(self, ephemeral_db_path, tmp_path):
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        eid = _seed_event(app.state.db, sid, event_id="42", tick=5, event_type="trade_shock")

        # Build a fake Kuzu result with two AFFECTS rows.
        mock_row_1 = [1, "usa", "Economy", "gdp", -0.05, 0.8, "short", 1, "usa-[TRADES_WITH]->china"]
        mock_row_2 = [2, "china", "Economy", "gdp", -0.03, 0.6, "medium", 2, ""]

        class _FakeKuzuResult:
            def __init__(self, rows):
                self._rows = list(rows)
                self._idx = 0

            def has_next(self):
                return self._idx < len(self._rows)

            def get_next(self):
                r = self._rows[self._idx]
                self._idx += 1
                return r

        fake_result = _FakeKuzuResult([mock_row_1, mock_row_2])

        # Patch Session.get_world so we never touch the filesystem.
        fake_world = MagicMock()
        fake_world.graph._conn.execute.return_value = fake_result

        with patch.object(
            app.state.sessions._cache[sid], "get_world", return_value=fake_world
        ):
            resp = client.get(
                f"/api/sessions/{sid}/consequences?event_id=42&tick=5"
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "nodes" in body
        assert "edges" in body
        # Source node is always present
        assert any(n["event_id"] == "42" for n in body["nodes"])
        # Two affected entity nodes added
        assert len(body["nodes"]) == 3  # source + usa + china
        assert len(body["edges"]) == 2

    def test_edge_shape(self, ephemeral_db_path, tmp_path):
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        _seed_event(app.state.db, sid, event_id="7", tick=3, event_type="crisis")

        class _Single:
            def __init__(self):
                self._done = False
            def has_next(self):
                return not self._done
            def get_next(self):
                self._done = True
                return [10, "germany", "Finance", "debt", -0.02, 0.7, "short", 1, "sig1"]

        fake_world = MagicMock()
        fake_world.graph._conn.execute.return_value = _Single()

        with patch.object(
            app.state.sessions._cache[sid], "get_world", return_value=fake_world
        ):
            resp = client.get(f"/api/sessions/{sid}/consequences?event_id=7&tick=3")

        assert resp.status_code == 200
        edges = resp.json()["edges"]
        assert len(edges) == 1
        e = edges[0]
        assert "from" in e
        assert "to" in e
        assert "weight" in e
        assert "rule" in e

    def test_node_shape(self, ephemeral_db_path, tmp_path):
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        _seed_event(app.state.db, sid, event_id="9", tick=1, event_type="summit")

        class _Single:
            def __init__(self):
                self._done = False
            def has_next(self):
                return not self._done
            def get_next(self):
                self._done = True
                return [3, "france", "Military", "readiness", 0.01, 0.9, "immediate", 1, ""]

        fake_world = MagicMock()
        fake_world.graph._conn.execute.return_value = _Single()

        with patch.object(
            app.state.sessions._cache[sid], "get_world", return_value=fake_world
        ):
            resp = client.get(f"/api/sessions/{sid}/consequences?event_id=9&tick=1")

        assert resp.status_code == 200
        nodes = resp.json()["nodes"]
        assert len(nodes) == 2  # source + france
        entity_node = next(n for n in nodes if n.get("entity_name") == "france")
        for key in ("event_id", "event_type", "tick", "impact", "confidence"):
            assert key in entity_node


class TestConsequencesErrorCases:
    """Verify 404 paths and graceful degradation."""

    def test_session_404_on_unknown_session(self, ephemeral_db_path, tmp_path):
        client = _client(ephemeral_db_path, tmp_path)
        resp = client.get(
            "/api/sessions/does-not-exist/consequences?event_id=1&tick=0"
        )
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "SessionNotFound"

    def test_event_404_on_unknown_event(self, ephemeral_db_path, tmp_path):
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        # Do NOT seed any event — the event_id lookup should 404.
        resp = client.get(
            f"/api/sessions/{sid}/consequences?event_id=nonexistent&tick=0"
        )
        assert resp.status_code == 404
        assert "event not found" in resp.json()["detail"]

    def test_degrades_gracefully_when_world_unavailable(self, ephemeral_db_path, tmp_path):
        """When get_world() raises (e.g. scenario file missing), endpoint
        still returns shape {nodes, edges} with a note."""
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        _seed_event(app.state.db, sid, event_id="55", tick=2, event_type="trade_shock")

        with patch.object(
            app.state.sessions._cache[sid], "get_world",
            side_effect=FileNotFoundError("scenario not found"),
        ):
            resp = client.get(
                f"/api/sessions/{sid}/consequences?event_id=55&tick=2"
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "nodes" in body
        assert "edges" in body
        # Source node still present
        assert any(n["event_id"] == "55" for n in body["nodes"])
        # Degradation note present
        assert "note" in body
        assert "cascade unavailable" in body["note"]

    def test_degrades_gracefully_when_event_id_not_numeric(self, ephemeral_db_path, tmp_path):
        """String event_ids that are not numeric can't be queried in Kuzu;
        endpoint returns source node with a note."""
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        eid = "evt_" + uuid.uuid4().hex[:8]
        _seed_event(app.state.db, sid, event_id=eid, tick=10, event_type="alert")

        # get_world() raises to trigger the numeric-check branch
        fake_world = MagicMock()
        # Simulate a world where graph._conn is present
        # but the event_id can't be converted to int → note returned instead
        with patch.object(
            app.state.sessions._cache[sid], "get_world", return_value=fake_world
        ):
            resp = client.get(
                f"/api/sessions/{sid}/consequences?event_id={eid}&tick=10"
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "nodes" in body
        assert "edges" in body
        assert "note" in body


class TestConsequencesMaxDepth:
    """Verify max_depth parameter is accepted and forwarded."""

    def test_max_depth_accepted(self, ephemeral_db_path, tmp_path):
        app = _app(ephemeral_db_path, tmp_path)
        client = TestClient(app)
        sid = _create_session(client)
        _seed_event(app.state.db, sid, event_id="3", tick=1, event_type="crisis")

        class _Empty:
            def has_next(self):
                return False

        fake_world = MagicMock()
        fake_world.graph._conn.execute.return_value = _Empty()

        with patch.object(
            app.state.sessions._cache[sid], "get_world", return_value=fake_world
        ):
            resp = client.get(
                f"/api/sessions/{sid}/consequences?event_id=3&tick=1&max_depth=3"
            )

        assert resp.status_code == 200
        # Verify max_depth was forwarded to the Kuzu query
        call_kwargs = fake_world.graph._conn.execute.call_args
        assert call_kwargs is not None
        # The second argument is the params dict
        params = call_kwargs[0][1]
        assert params.get("max_depth") == 3

    def test_max_depth_out_of_range_returns_422(self, ephemeral_db_path, tmp_path):
        client = _client(ephemeral_db_path, tmp_path)
        sid = _create_session(client)
        resp = client.get(
            f"/api/sessions/{sid}/consequences?event_id=1&tick=0&max_depth=99"
        )
        assert resp.status_code == 422
