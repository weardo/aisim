from __future__ import annotations

import time

import pytest

from aisim.api_server.db import init_schema, open_connection
from aisim.api_server.jobs import JobRegistry


@pytest.fixture
def registry(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    reg = JobRegistry(conn, max_workers=2, job_ttl_seconds=3600)
    yield reg
    reg.shutdown()


def test_submit_returns_job_id_and_pending_status(registry):
    def work():
        return 42
    job_id = registry.submit(fn=work, endpoint="POST /test")
    job = registry.get(job_id)
    assert job is not None
    assert job.status in ("pending", "running", "done")


def test_completed_job_stores_result(registry):
    def work():
        return {"answer": 42}
    job_id = registry.submit(fn=work, endpoint="POST /test")
    for _ in range(20):
        job = registry.get(job_id)
        if job.status in ("done", "failed"):
            break
        time.sleep(0.1)
    assert job.status == "done"
    assert job.result == {"answer": 42}


def test_failed_job_stores_error(registry):
    def work():
        raise ValueError("intentional")
    job_id = registry.submit(fn=work, endpoint="POST /test")
    for _ in range(20):
        job = registry.get(job_id)
        if job.status in ("done", "failed"):
            break
        time.sleep(0.1)
    assert job.status == "failed"
    assert job.error["code"] == "ValueError"
    assert "intentional" in job.error["message"]


def test_job_persists_across_registry_restart(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    reg1 = JobRegistry(conn, max_workers=1, job_ttl_seconds=3600)
    job_id = reg1.submit(fn=lambda: 99, endpoint="POST /test")
    for _ in range(20):
        if reg1.get(job_id).status == "done":
            break
        time.sleep(0.1)
    reg1.shutdown()

    reg2 = JobRegistry(conn, max_workers=1, job_ttl_seconds=3600)
    job = reg2.get(job_id)
    assert job is not None
    assert job.status == "done"
    assert job.result == 99
    reg2.shutdown()


def test_running_job_reset_to_failed_on_restart(ephemeral_db_path):
    """A job in `running` status at shutdown should reset to failed with
    code=ServerRestart when the registry reopens."""
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    conn.execute(
        "INSERT INTO jobs (job_id, status, submitted_at, endpoint) "
        "VALUES ('stuck1', 'running', NOW(), 'POST /test')",
    )
    reg = JobRegistry(conn, max_workers=1, job_ttl_seconds=3600)
    job = reg.get("stuck1")
    assert job.status == "failed"
    assert job.error["code"] == "ServerRestart"
    reg.shutdown()
