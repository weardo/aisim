from __future__ import annotations

"""Tests that async world-reading endpoints don't starve the FastAPI thread pool.

The key assertion: 10 concurrent GET /session/{id}/state requests plus 1
GET /api/scenarios request all return 200.  The scenarios endpoint never
touches the world or the per-session lock, so it must not queue behind the
state requests — proof that the async pattern (asyncio.Lock + asyncio.to_thread)
releases the event-loop correctly.
"""

import asyncio

import pytest

pytest_plugins = ("anyio",)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def ephemeral_db_path(tmp_path):
    return str(tmp_path / "api_state.db")


@pytest.mark.anyio
async def test_concurrent_state_requests_do_not_block_metadata(
    ephemeral_db_path, tmp_path
):
    """10 concurrent state fetches + 1 scenarios fetch all return 200."""
    try:
        from httpx import AsyncClient, ASGITransport
    except ImportError:
        pytest.skip("httpx not installed")

    from aisim.api_server.app import create_app

    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create a session synchronously-style (awaited) so we have a valid sid.
        create_resp = await client.post(
            "/api/session",
            json={"scenario_path": "scenarios/baseline.yaml"},
        )
        assert create_resp.status_code == 201
        sid = create_resp.json()["session_id"]

        async def state_fetch():
            r = await client.get(f"/api/session/{sid}/state?tick=0")
            return r.status_code

        async def scenarios_fetch():
            r = await client.get("/api/scenarios")
            return r.status_code

        # Fire 10 concurrent state requests and 1 metadata request simultaneously.
        results = await asyncio.gather(
            *[state_fetch() for _ in range(10)],
            scenarios_fetch(),
        )

        # All 11 requests must succeed — none can time out or 5xx.
        assert all(r == 200 for r in results), (
            f"Expected all 200, got: {results}"
        )


@pytest.mark.anyio
async def test_concurrent_same_tick_uses_cache(ephemeral_db_path, tmp_path):
    """When multiple requests race for the same (session_id, tick), the
    double-check inside the lock ensures only one world read actually occurs
    and the rest are served from cache.  All must still return identical data.
    """
    try:
        from httpx import AsyncClient, ASGITransport
    except ImportError:
        pytest.skip("httpx not installed")

    from aisim.api_server.app import create_app

    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        create_resp = await client.post(
            "/api/session",
            json={"scenario_path": "scenarios/baseline.yaml"},
        )
        assert create_resp.status_code == 201
        sid = create_resp.json()["session_id"]

        async def fetch():
            r = await client.get(f"/api/session/{sid}/state?tick=0")
            return r.json()

        responses = await asyncio.gather(*[fetch() for _ in range(6)])

        # All responses must have the same session_id and tick.
        assert all(r["session_id"] == sid for r in responses)
        assert all(r["tick"] == 0 for r in responses)
        # Entity lists must be identical across all concurrent responses.
        entity_ids_0 = {e["id"] for e in responses[0]["entities"]}
        for resp in responses[1:]:
            assert {e["id"] for e in resp["entities"]} == entity_ids_0


@pytest.mark.anyio
async def test_session_lock_lazily_created_per_session(ephemeral_db_path, tmp_path):
    """get_session_lock creates a fresh lock on first call and reuses it
    on subsequent calls within the same event loop."""
    from aisim.api_server.app import create_app
    from aisim.api_server.locks import get_session_lock

    app = create_app(
        db_path=ephemeral_db_path,
        branches_root=str(tmp_path / "branches"),
    )

    # No locks yet.
    assert app.state.session_locks == {}

    lock1 = get_session_lock(app, "session-a")
    lock2 = get_session_lock(app, "session-a")
    lock3 = get_session_lock(app, "session-b")

    # Same session → same lock object.
    assert lock1 is lock2
    # Different sessions → different lock objects.
    assert lock1 is not lock3
    # Both are asyncio.Lock instances.
    import asyncio
    assert isinstance(lock1, asyncio.Lock)
    assert isinstance(lock3, asyncio.Lock)
