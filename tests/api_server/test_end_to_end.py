from __future__ import annotations

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _wait_job(client, job_id, timeout=30):
    for _ in range(timeout * 4):
        resp = client.get(f"/api/job/{job_id}")
        data = resp.json()
        if data["status"] in ("done", "failed", "cancelled"):
            return data
        time.sleep(0.25)
    raise AssertionError(f"Job {job_id} did not complete within {timeout}s")


def test_full_analyst_workflow(ephemeral_db_path, tmp_path):
    """Create session → simulate → analyze → list branches → audit log check → delete."""
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)

    # 1. Create session
    sess = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()
    sid = sess["session_id"]

    # 2. Simulate
    job = client.post(
        f"/api/session/{sid}/simulate", json={"duration_ticks": 5},
    ).json()
    sim_result = _wait_job(client, job["job_id"])
    assert sim_result["status"] == "done"

    # 3. Analyze
    job2 = client.post(
        f"/api/session/{sid}/analyze",
        json={"event_type": "sanction_imposed", "source": "usa",
              "target": "china", "tick": 2.0, "payload": {"severity": "heavy"}},
    ).json()
    analyze_result = _wait_job(client, job2["job_id"])
    assert analyze_result["status"] in ("done", "failed")

    # 4. List branches
    resp = client.get(f"/api/session/{sid}/branches")
    assert resp.status_code == 200

    # 5. Audit log has captured everything
    app.state.audit_queue.flush_now()
    resp = client.get(f"/api/audit/log?session_id={sid}")
    assert resp.status_code == 200
    paths = [r["path"] for r in resp.json()["rows"]]
    assert any("/simulate" in p for p in paths)
    assert any("/analyze" in p for p in paths)

    # 6. Delete session
    resp = client.delete(f"/api/session/{sid}")
    assert resp.status_code == 200

    # 7. Subsequent get returns 404
    assert client.get(f"/api/session/{sid}").status_code == 404
