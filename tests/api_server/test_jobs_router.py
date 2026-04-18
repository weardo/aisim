from __future__ import annotations

import time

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
