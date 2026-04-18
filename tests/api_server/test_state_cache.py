from __future__ import annotations

"""Unit tests for aisim.api_server.state_cache.StateCache."""

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app
from aisim.api_server.state_cache import StateCache


# ---------------------------------------------------------------------------
# Pure unit tests — no HTTP
# ---------------------------------------------------------------------------

class TestStateCacheUnit:
    """Verify StateCache behaviour in isolation."""

    def test_miss_returns_none(self):
        cache = StateCache()
        assert cache.get("s1", 0) is None

    def test_put_then_get_returns_value(self):
        cache = StateCache()
        payload = {"session_id": "s1", "tick": 5, "entities": [], "relationships": []}
        cache.put("s1", 5, payload)
        assert cache.get("s1", 5) == payload

    def test_error_responses_are_not_cached(self):
        cache = StateCache()
        err = {"session_id": "s1", "tick": 0, "entities": [], "relationships": [],
               "error": "something went wrong"}
        cache.put("s1", 0, err)
        assert cache.get("s1", 0) is None

    def test_lru_eviction_at_maxsize(self):
        cache = StateCache(maxsize=3)
        for i in range(3):
            cache.put("s", i, {"session_id": "s", "tick": i,
                                "entities": [], "relationships": []})
        # All three present
        assert len(cache) == 3
        # Adding a fourth should evict the LRU entry (tick=0)
        cache.put("s", 3, {"session_id": "s", "tick": 3,
                            "entities": [], "relationships": []})
        assert len(cache) == 3
        assert cache.get("s", 0) is None   # evicted
        assert cache.get("s", 1) is not None
        assert cache.get("s", 2) is not None
        assert cache.get("s", 3) is not None

    def test_get_refreshes_lru_order(self):
        cache = StateCache(maxsize=3)
        for i in range(3):
            cache.put("s", i, {"session_id": "s", "tick": i,
                                "entities": [], "relationships": []})
        # Access tick=0 — moves it to MRU; tick=1 becomes LRU
        cache.get("s", 0)
        # Insert a new entry — should evict tick=1 (oldest not recently used)
        cache.put("s", 99, {"session_id": "s", "tick": 99,
                             "entities": [], "relationships": []})
        assert cache.get("s", 1) is None   # evicted
        assert cache.get("s", 0) is not None
        assert cache.get("s", 2) is not None
        assert cache.get("s", 99) is not None

    def test_invalidate_session_removes_all_entries(self):
        cache = StateCache()
        for tick in range(5):
            cache.put("s1", tick, {"session_id": "s1", "tick": tick,
                                   "entities": [], "relationships": []})
        cache.put("s2", 0, {"session_id": "s2", "tick": 0,
                             "entities": [], "relationships": []})
        cache.invalidate_session("s1")
        for tick in range(5):
            assert cache.get("s1", tick) is None
        # Other session unaffected
        assert cache.get("s2", 0) is not None

    def test_invalidate_nonexistent_session_is_noop(self):
        cache = StateCache()
        cache.invalidate_session("ghost")  # must not raise

    def test_clear_empties_cache(self):
        cache = StateCache()
        cache.put("s", 0, {"session_id": "s", "tick": 0,
                            "entities": [], "relationships": []})
        cache.clear()
        assert len(cache) == 0

    def test_len_reflects_entry_count(self):
        cache = StateCache()
        assert len(cache) == 0
        cache.put("s", 0, {"session_id": "s", "tick": 0,
                            "entities": [], "relationships": []})
        assert len(cache) == 1


# ---------------------------------------------------------------------------
# Integration tests — HTTP via TestClient
# ---------------------------------------------------------------------------

def _client(ephemeral_db_path, tmp_path) -> TestClient:
    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )
    return TestClient(app)


def test_repeated_state_request_is_served_from_cache(ephemeral_db_path, tmp_path):
    """Second call for the same (session, tick) should be significantly faster."""
    client = _client(ephemeral_db_path, tmp_path)

    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]

    # First call — cold (may do Parquet + Kuzu I/O)
    t0 = time.perf_counter()
    r1 = client.get(f"/api/session/{sid}/state?tick=0")
    first_ms = (time.perf_counter() - t0) * 1000
    assert r1.status_code == 200

    # Second call — should be a cache hit
    t1 = time.perf_counter()
    r2 = client.get(f"/api/session/{sid}/state?tick=0")
    second_ms = (time.perf_counter() - t1) * 1000
    assert r2.status_code == 200

    # Responses must be identical
    assert r1.json() == r2.json()

    # Cache hit should complete well under the cold path.
    # Threshold is intentionally generous (200 ms) to avoid flakiness when
    # the full test suite runs many workers concurrently on a single laptop.
    # A true cache hit (pure dict lookup) will typically complete in < 5 ms;
    # the generous ceiling only guards against total regressions.
    assert second_ms < 200, (
        f"Cache hit took {second_ms:.1f} ms (expected < 200 ms). "
        f"First call: {first_ms:.1f} ms."
    )


def test_delete_session_invalidates_cache(ephemeral_db_path, tmp_path):
    """After DELETE /session/{id}, a follow-up state request should 404."""
    client = _client(ephemeral_db_path, tmp_path)

    sess_resp = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"}
    )
    assert sess_resp.status_code == 201
    sid = sess_resp.json()["session_id"]

    # Warm the cache
    r1 = client.get(f"/api/session/{sid}/state?tick=0")
    assert r1.status_code == 200

    # Delete the session
    del_resp = client.delete(f"/api/session/{sid}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

    # After deletion the session no longer exists — 404 confirms stale data
    # is not leaked from the cache (cache invalidation prevents a phantom hit,
    # and _require_session raises SessionNotFoundError regardless).
    r2 = client.get(f"/api/session/{sid}/state?tick=0")
    assert r2.status_code == 404
