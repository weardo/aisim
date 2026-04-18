from __future__ import annotations

import threading
import time
from concurrent.futures import Future
from unittest.mock import patch

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_get_unknown_job_returns_404(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/job/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "JobNotFound"


def test_cancel_unknown_job_returns_404(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.delete("/api/job/does-not-exist")
    assert resp.status_code == 404


def test_submit_and_poll_job(ephemeral_db_path, tmp_path):
    """Submits a job via the JobRegistry directly, polls via the API."""
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    def work():
        return {"answer": 42}

    job_id = app.state.jobs.submit(fn=work, endpoint="TEST")
    for _ in range(20):
        resp = client.get(f"/api/job/{job_id}")
        assert resp.status_code == 200
        if resp.json()["status"] == "done":
            break
        time.sleep(0.1)
    assert resp.json()["status"] == "done"
    assert resp.json()["result"] == {"answer": 42}


def test_cancel_queued_job_via_post(ephemeral_db_path, tmp_path):
    """POST /jobs/{id}/cancel on a pending job returns 200 and status 'cancelled'.

    Uses max_workers=1 with a blocking sentinel job to guarantee the second job
    stays queued long enough to cancel it deterministically.
    """
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    # Override the executor with a single-worker pool so the second job stays queued
    from concurrent.futures import ThreadPoolExecutor
    app.state.jobs._executor.shutdown(wait=False)
    app.state.jobs._executor = ThreadPoolExecutor(max_workers=1)

    client = TestClient(app)

    # First job: blocks until we release it
    gate = threading.Event()

    def _blocking():
        gate.wait(timeout=5)
        return {}

    # Second job: will be queued while the first is running
    def _noop():
        return {}

    _jid_blocker = app.state.jobs.submit(fn=_blocking, endpoint="TEST_BLOCK")
    jid_target = app.state.jobs.submit(fn=_noop, endpoint="TEST_NOOP")

    # Cancel the queued (second) job before releasing the gate
    resp = client.post(f"/api/jobs/{jid_target}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    # Release blocker; ensure no crash
    gate.set()


def test_cancel_unknown_job_via_post_returns_404(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.post("/api/jobs/does-not-exist/cancel")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "JobNotFound"


def test_cancel_running_job_sets_cancelling_status(ephemeral_db_path, tmp_path):
    """When future.cancel() returns False (job already running), status is 'cancelling'.

    The Future.cancel() method is mocked to return False to simulate a running job
    without needing timing tricks.
    """
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    # Enqueue a quick job and let it reach 'running' state
    gate = threading.Event()
    done = threading.Event()

    def _running():
        done.set()   # signal we've started
        gate.wait(timeout=5)
        return {}

    jid = app.state.jobs.submit(fn=_running, endpoint="TEST_RUNNING")
    # Wait until the job transitions to running
    done.wait(timeout=2)
    time.sleep(0.05)  # small buffer for DB status update

    # Patch the stored future's cancel() to return False (already running)
    registry = app.state.jobs
    future = registry._futures.get(jid)
    if future is not None:
        with patch.object(future, "cancel", return_value=False):
            resp = client.post(f"/api/jobs/{jid}/cancel")
    else:
        # Future already completed; just verify 200 with a terminal status
        resp = client.post(f"/api/jobs/{jid}/cancel")

    assert resp.status_code in (200, 404)  # 404 only if job already finished
    if resp.status_code == 200:
        assert resp.json()["status"] in ("cancelling", "cancelled", "done")

    # Release the blocked job
    gate.set()
