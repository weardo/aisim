from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_concurrent_session_creation_does_not_corrupt_db(
    ephemeral_db_path: str, tmp_path
):
    """Eight threads each create and read back 10 sessions concurrently.

    Before the per-cursor fix this would crash with DuckDB InternalException
    (NULL dereference) because all threads shared one connection handle.
    After the fix every call opens a fresh cursor so the shared connection's
    active-query state is never accessed from more than one thread at a time.
    """
    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "b"),
    )
    client = TestClient(app)

    errors: list[Exception] = []

    def worker():
        try:
            for _ in range(10):
                r = client.post(
                    "/api/session",
                    json={"scenario_path": "scenarios/baseline.yaml"},
                )
                assert r.status_code == 201, f"create failed: {r.text}"
                sid = r.json()["session_id"]
                r = client.get(f"/api/session/{sid}")
                assert r.status_code == 200, f"get failed: {r.text}"
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert not errors, f"Concurrent access produced errors: {errors[:3]}"

    # Verify the DB is still coherent after the thrash
    r = client.get("/api/sessions")
    assert r.status_code == 200
    body = r.json()
    assert len(body["sessions"]) >= 80, (
        f"Expected >= 80 sessions (8 workers × 10), got {len(body['sessions'])}"
    )
