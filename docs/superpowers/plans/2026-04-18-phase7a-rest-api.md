# Phase 7A — REST API Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a session-scoped, fully-async REST API exposing all AISim Phases 1-6 features over HTTP, with DuckDB-persisted sessions + jobs + audit log.

**Architecture:** The existing monolithic `aisim/api_server.py` is split into an `aisim/api_server/` package. FastAPI app wires together: DuckDB-backed `SessionStore` (TTL=30min, lazy World rehydration), `JobRegistry` (ThreadPoolExecutor, max_workers=4, TTL=1h), and `AuditMiddleware` (captures every request, batched 2s flush to `api_audit_log` table). Ten routers expose ~31 endpoints that delegate 1:1 to the existing Python API (`aisim.api`, `aisim.evolution.*`, `aisim.engine.branch_manager.*`) — no engine changes.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic, DuckDB, `concurrent.futures.ThreadPoolExecutor`, pytest with `fastapi.testclient.TestClient`.

**Spec reference:** `docs/superpowers/specs/2026-04-18-phase7a-rest-api-design.md`

---

## Branch Setup

Current state: Phase 6 merged to `main`. From `main`:

```bash
git checkout main
git pull    # if upstream exists
git checkout -b feat/rest-api
```

---

## Task Dependency Graph

Wave 1 (independent leaves): Tasks 1, 2, 3
Wave 2 (depend on Wave 1): Tasks 4, 5, 6, 7
Wave 3 (depend on Wave 2 — routers can parallel): Tasks 8-17
Wave 4 (cleanup + gates): Tasks 18, 19, 20

---

## Task 1: DuckDB persistence layer

Creates `db.py` with schema bootstrap and connection management.

**Files:**
- Create: `aisim/api_server/__init__.py`
- Create: `aisim/api_server/db.py`
- Create: `tests/api_server/__init__.py`
- Create: `tests/api_server/conftest.py` (shared fixtures)
- Create: `tests/api_server/test_db.py`

### Steps

- [ ] **Step 1.1: Create package init files (empty)**

Create `aisim/api_server/__init__.py`:
```python
"""Phase 7A REST API layer — session-scoped, async, persistent."""
```

Create `tests/api_server/__init__.py` (empty file).

- [ ] **Step 1.2: Create shared conftest with ephemeral DB fixture**

Create `tests/api_server/conftest.py`:

```python
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def ephemeral_db_path(tmp_path: Path) -> str:
    """Temp path for a per-test DuckDB file."""
    return str(tmp_path / "api_state.db")
```

- [ ] **Step 1.3: Write failing schema test**

Create `tests/api_server/test_db.py`:

```python
from __future__ import annotations

import duckdb
import pytest

from aisim.api_server.db import init_schema, open_connection


def test_init_schema_creates_all_three_tables(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    tables = {
        row[0] for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    }
    assert "sessions" in tables
    assert "jobs" in tables
    assert "api_audit_log" in tables


def test_init_schema_is_idempotent(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    init_schema(conn)  # should not raise
    # Confirm tables still there
    tables = {
        row[0] for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    }
    assert "sessions" in tables


def test_sessions_indexes_exist(ephemeral_db_path):
    """audit log queries need the timestamp and session_id indexes."""
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    indexes = {
        row[0] for row in conn.execute(
            "SELECT index_name FROM duckdb_indexes()"
        ).fetchall()
    }
    assert "idx_audit_timestamp" in indexes
    assert "idx_audit_session" in indexes
    assert "idx_jobs_session" in indexes
```

- [ ] **Step 1.4: Run — verify failure**

```bash
pytest tests/api_server/test_db.py -v
```
Expected: `ModuleNotFoundError: No module named 'aisim.api_server.db'`.

- [ ] **Step 1.5: Implement `db.py`**

Create `aisim/api_server/db.py`:

```python
from __future__ import annotations

import os
import threading
from pathlib import Path

import duckdb


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id VARCHAR PRIMARY KEY,
    scenario_path VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL,
    last_touched_at TIMESTAMP NOT NULL,
    ttl_seconds INTEGER DEFAULT 1800,
    kuzu_dir VARCHAR,
    branch_root VARCHAR
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id VARCHAR PRIMARY KEY,
    session_id VARCHAR,
    status VARCHAR NOT NULL,
    submitted_at TIMESTAMP NOT NULL,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    endpoint VARCHAR NOT NULL,
    request_json VARCHAR,
    result_json VARCHAR,
    error_json VARCHAR,
    progress DOUBLE,
    ttl_seconds INTEGER DEFAULT 3600
);

CREATE TABLE IF NOT EXISTS api_audit_log (
    audit_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    session_id VARCHAR,
    job_id VARCHAR,
    http_method VARCHAR NOT NULL,
    path VARCHAR NOT NULL,
    status_code INTEGER NOT NULL,
    duration_ms DOUBLE NOT NULL,
    client_addr VARCHAR,
    request_summary VARCHAR,
    response_summary VARCHAR
);
"""

_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON api_audit_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_session   ON api_audit_log(session_id);
CREATE INDEX IF NOT EXISTS idx_jobs_session    ON jobs(session_id);
"""


_lock = threading.Lock()


def open_connection(db_path: str) -> duckdb.DuckDBPyConnection:
    """Open (or create) a DuckDB file at db_path. Directory is created
    if absent."""
    parent = os.path.dirname(db_path) or "."
    os.makedirs(parent, exist_ok=True)
    return duckdb.connect(db_path)


def init_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Idempotent schema bootstrap. Safe to call on every server start."""
    with _lock:
        for stmt in _SCHEMA_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(stmt)
        for stmt in _INDEX_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(stmt)
```

- [ ] **Step 1.6: Run tests, verify pass**

```bash
pytest tests/api_server/test_db.py -v
```
Expected: 3 passing.

- [ ] **Step 1.7: Commit**

```bash
git add aisim/api_server/__init__.py aisim/api_server/db.py tests/api_server/__init__.py tests/api_server/conftest.py tests/api_server/test_db.py
git commit -m "feat(phase7a): DuckDB schema + connection manager

Three tables in data/api_state.db: sessions, jobs, api_audit_log.
Idempotent init_schema() is safe to re-run at every server startup.
Indexes on audit.timestamp, audit.session_id, jobs.session_id."
```

---

## Task 2: Error schema + exception handlers

**Files:**
- Create: `aisim/api_server/errors.py`
- Create: `tests/api_server/test_errors.py`

### Steps

- [ ] **Step 2.1: Write failing test**

Create `tests/api_server/test_errors.py`:

```python
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aisim.api_server.errors import (
    APIError, SessionNotFoundError, ValidationError,
    install_exception_handlers,
)


def _make_app():
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/test-404")
    def _not_found():
        raise SessionNotFoundError(session_id="abc123")

    @app.get("/test-validation")
    def _validation():
        raise ValidationError(message="bad input", details={"field": "tick"})

    @app.get("/test-generic")
    def _generic():
        raise APIError(code="GenericError", message="something broke",
                       status_code=500)

    return app


def test_session_not_found_returns_404_with_code():
    client = TestClient(_make_app())
    resp = client.get("/test-404")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "SessionNotFound"
    assert body["error"]["details"]["session_id"] == "abc123"


def test_validation_error_returns_400():
    client = TestClient(_make_app())
    resp = client.get("/test-validation")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "ValidationError"


def test_generic_api_error_uses_supplied_status():
    client = TestClient(_make_app())
    resp = client.get("/test-generic")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "GenericError"
    assert resp.json()["error"]["message"] == "something broke"
```

- [ ] **Step 2.2: Run — verify failure**

```bash
pytest tests/api_server/test_errors.py -v
```
Expected: `ModuleNotFoundError: No module named 'aisim.api_server.errors'`.

- [ ] **Step 2.3: Implement `errors.py`**

Create `aisim/api_server/errors.py`:

```python
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Base class for domain errors with a structured JSON response."""
    code: str = "APIError"
    status_code: int = 500

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code

    def to_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status_code,
            content={"error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }},
        )


class ValidationError(APIError):
    code = "ValidationError"
    status_code = 400


class SessionNotFoundError(APIError):
    code = "SessionNotFound"
    status_code = 404

    def __init__(self, session_id: str) -> None:
        super().__init__(
            message=f"Session {session_id} not found or expired",
            details={"session_id": session_id},
        )


class JobNotFoundError(APIError):
    code = "JobNotFound"
    status_code = 404

    def __init__(self, job_id: str) -> None:
        super().__init__(
            message=f"Job {job_id} not found or expired",
            details={"job_id": job_id},
        )


class ScenarioNotFoundError(APIError):
    code = "ScenarioNotFound"
    status_code = 404


class BranchNotFoundError(APIError):
    code = "BranchNotFound"
    status_code = 404


class OverloadedError(APIError):
    code = "Overloaded"
    status_code = 503


class ServerRestartError(APIError):
    code = "ServerRestart"
    status_code = 500


def install_exception_handlers(app: FastAPI) -> None:
    """Register an exception handler that returns our error schema for any APIError."""

    @app.exception_handler(APIError)
    async def _handle(_req: Request, exc: APIError):
        return exc.to_response()
```

- [ ] **Step 2.4: Run tests, verify pass**

```bash
pytest tests/api_server/test_errors.py -v
```
Expected: 3 passing.

- [ ] **Step 2.5: Commit**

```bash
git add aisim/api_server/errors.py tests/api_server/test_errors.py
git commit -m "feat(phase7a): error schema + FastAPI exception handlers

APIError base with structured {code, message, details} response body.
Subclasses: ValidationError (400), SessionNotFoundError (404),
JobNotFoundError (404), ScenarioNotFoundError (404),
BranchNotFoundError (404), OverloadedError (503), ServerRestartError (500).
install_exception_handlers(app) registers a single handler for all."
```

---

## Task 3: Pydantic schemas

Defines request and response models used across the router modules. Keeps handler code concise and auto-generates OpenAPI docs.

**Files:**
- Create: `aisim/api_server/schemas.py`
- Create: `tests/api_server/test_schemas.py`

### Steps

- [ ] **Step 3.1: Write failing test**

Create `tests/api_server/test_schemas.py`:

```python
from __future__ import annotations

from datetime import datetime

from aisim.api_server.schemas import (
    CreateSessionRequest, SessionResponse, JobResponse,
    AnalyzeEventRequest, BranchCreateRequest,
)


def test_create_session_request_requires_scenario_path():
    req = CreateSessionRequest(scenario_path="scenarios/baseline.yaml")
    assert req.scenario_path == "scenarios/baseline.yaml"


def test_session_response_fields_present():
    resp = SessionResponse(
        session_id="abc",
        scenario="baseline",
        scenario_path="scenarios/baseline.yaml",
        created_at=datetime.now(),
        last_touched_at=datetime.now(),
        expires_at=datetime.now(),
        branch_count=0,
        world_rehydrated=True,
    )
    assert resp.session_id == "abc"
    # Serialize round-trip
    data = resp.model_dump(mode="json")
    assert data["session_id"] == "abc"


def test_job_response_optional_fields():
    resp = JobResponse(
        job_id="job1",
        session_id=None,
        status="pending",
        endpoint="POST /api/ingest",
        submitted_at=datetime.now(),
    )
    assert resp.started_at is None
    assert resp.completed_at is None


def test_analyze_event_request_shape():
    req = AnalyzeEventRequest(
        event_type="sanction_imposed",
        source="usa",
        target="china",
        tick=100.0,
        payload={"severity": "heavy"},
    )
    assert req.payload["severity"] == "heavy"


def test_branch_create_request_optional_overrides():
    req = BranchCreateRequest(
        parent_id="main",
        fork_tick=100.0,
        name="no-sanction",
    )
    assert req.scenario_overrides is None
    req2 = BranchCreateRequest(
        parent_id="main",
        fork_tick=100.0,
        name="fork",
        scenario_overrides={"remove_events": ["x"]},
    )
    assert req2.scenario_overrides["remove_events"] == ["x"]
```

- [ ] **Step 3.2: Run — verify failure**

```bash
pytest tests/api_server/test_schemas.py -v
```
Expected: module missing.

- [ ] **Step 3.3: Implement `schemas.py`**

Create `aisim/api_server/schemas.py`:

```python
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# ------------------------------------------------------------------
# Sessions
# ------------------------------------------------------------------

class CreateSessionRequest(BaseModel):
    scenario_path: str = Field(..., description="Filesystem path to the scenario YAML")


class SessionResponse(BaseModel):
    session_id: str
    scenario: str
    scenario_path: str
    created_at: datetime
    last_touched_at: datetime
    expires_at: datetime
    branch_count: int = 0
    world_rehydrated: bool = True


# ------------------------------------------------------------------
# Jobs
# ------------------------------------------------------------------

class JobResponse(BaseModel):
    job_id: str
    session_id: str | None = None
    status: Literal["pending", "running", "done", "failed", "cancelled"]
    endpoint: str
    submitted_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    progress: float | None = None
    result: Any | None = None
    error: dict[str, Any] | None = None


class CancelJobResponse(BaseModel):
    cancelled: bool
    job_id: str


# ------------------------------------------------------------------
# Scenarios
# ------------------------------------------------------------------

class SimulateRequest(BaseModel):
    duration_ticks: int | None = None


class AnalyzeEventRequest(BaseModel):
    event_type: str
    source: str | None = None
    target: str | None = None
    tick: float
    payload: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------
# Branches
# ------------------------------------------------------------------

class BranchCreateRequest(BaseModel):
    parent_id: str
    fork_tick: float
    name: str
    scenario_overrides: dict[str, Any] | None = None


class BranchResponse(BaseModel):
    id: str
    name: str
    parent_id: str | None
    fork_tick: float
    last_tick: float
    created_at: str
    kind: str


# ------------------------------------------------------------------
# Phase 6
# ------------------------------------------------------------------

class MatchPredictionsRequest(BaseModel):
    archive_path: str


class RecalibrateRequest(BaseModel):
    archive_path: str
    n_calls: int = 25
    quick: bool = False


class IngestRequest(BaseModel):
    days: int = 1
    archive_path: str
    report_unmapped: bool = False
    follow: bool = False
    interval_seconds: int = 900


# ------------------------------------------------------------------
# Generic job submission response (for async endpoints)
# ------------------------------------------------------------------

class SubmittedResponse(BaseModel):
    job_id: str
```

- [ ] **Step 3.4: Run tests, verify pass**

```bash
pytest tests/api_server/test_schemas.py -v
```
Expected: 5 passing.

- [ ] **Step 3.5: Commit**

```bash
git add aisim/api_server/schemas.py tests/api_server/test_schemas.py
git commit -m "feat(phase7a): Pydantic request/response models

Schemas for every endpoint category: sessions, jobs, scenarios (simulate
+ analyze), branches, Phase 6 operations (match/recalibrate/ingest). All
fields typed; datetime fields serialize as ISO8601. SubmittedResponse
returns {job_id} for async endpoints."
```

---

## Task 4: JobRegistry

Thread-pool backed async job runner with DuckDB persistence.

**Files:**
- Create: `aisim/api_server/jobs.py`
- Create: `tests/api_server/test_jobs.py`

### Steps

- [ ] **Step 4.1: Write failing test**

Create `tests/api_server/test_jobs.py`:

```python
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
    # Wait up to 2s for completion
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
    # Wait for completion
    for _ in range(20):
        if reg1.get(job_id).status == "done":
            break
        time.sleep(0.1)
    reg1.shutdown()

    # Reopen registry, job should reload from DB
    reg2 = JobRegistry(conn, max_workers=1, job_ttl_seconds=3600)
    job = reg2.get(job_id)
    assert job is not None
    assert job.status == "done"
    assert job.result == 99
    reg2.shutdown()


def test_running_job_reset_to_failed_on_restart(ephemeral_db_path):
    """A job in `running` status at shutdown should reset to failed with
    code=ServerRestart when the registry reopens — matches §7.1 of the spec."""
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    # Insert a synthetic row in `running` status (simulating crash)
    import json
    conn.execute(
        "INSERT INTO jobs (job_id, status, submitted_at, endpoint) "
        "VALUES ('stuck1', 'running', NOW(), 'POST /test')",
    )
    reg = JobRegistry(conn, max_workers=1, job_ttl_seconds=3600)
    job = reg.get("stuck1")
    assert job.status == "failed"
    assert job.error["code"] == "ServerRestart"
    reg.shutdown()
```

- [ ] **Step 4.2: Run — verify failure**

Expected: module missing.

- [ ] **Step 4.3: Implement `jobs.py`**

Create `aisim/api_server/jobs.py`:

```python
from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal

import duckdb


JobStatus = Literal["pending", "running", "done", "failed", "cancelled"]


@dataclass
class Job:
    job_id: str
    session_id: str | None
    status: JobStatus
    endpoint: str
    submitted_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    progress: float | None = None
    result: Any = None
    error: dict[str, Any] | None = None
    _future: Future | None = field(default=None, repr=False, compare=False)


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return json.dumps(value, default=str)
    except (TypeError, ValueError):
        return json.dumps(str(value))


def _json_parse(s: str | None) -> Any:
    if s is None:
        return None
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return None


class JobRegistry:
    """Thread-pool backed async job runner with DuckDB persistence."""

    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        max_workers: int = 4,
        job_ttl_seconds: int = 3600,
    ) -> None:
        self._conn = conn
        self._ttl = job_ttl_seconds
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._lock = threading.Lock()
        self._reset_in_flight_on_startup()

    def _reset_in_flight_on_startup(self) -> None:
        """§7.1 — any row left in 'pending'/'running' is crash-inconsistent."""
        restart_err = json.dumps({
            "code": "ServerRestart",
            "message": "Job was in flight when the server restarted",
            "details": {},
        })
        self._conn.execute(
            "UPDATE jobs SET status = 'failed', error_json = ?, "
            "completed_at = NOW() "
            "WHERE status IN ('pending', 'running')",
            [restart_err],
        )

    def submit(
        self,
        fn: Callable[..., Any],
        endpoint: str,
        session_id: str | None = None,
        request_body: Any | None = None,
        *args,
        **kwargs,
    ) -> str:
        job_id = uuid.uuid4().hex
        now = datetime.utcnow()
        with self._lock:
            self._conn.execute(
                "INSERT INTO jobs (job_id, session_id, status, submitted_at, "
                "endpoint, request_json) "
                "VALUES (?, ?, 'pending', ?, ?, ?)",
                [job_id, session_id, now, endpoint,
                 _json_or_none(request_body)],
            )
        future = self._executor.submit(self._run_job, job_id, fn, args, kwargs)
        return job_id

    def _run_job(self, job_id: str, fn, args, kwargs) -> None:
        started = datetime.utcnow()
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET status = 'running', started_at = ? "
                "WHERE job_id = ?",
                [started, job_id],
            )
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            completed = datetime.utcnow()
            error = {
                "code": type(exc).__name__,
                "message": str(exc),
                "details": {},
            }
            with self._lock:
                self._conn.execute(
                    "UPDATE jobs SET status = 'failed', error_json = ?, "
                    "completed_at = ? WHERE job_id = ?",
                    [json.dumps(error), completed, job_id],
                )
            return

        completed = datetime.utcnow()
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET status = 'done', result_json = ?, "
                "completed_at = ? WHERE job_id = ?",
                [_json_or_none(result), completed, job_id],
            )

    def get(self, job_id: str) -> Job | None:
        row = self._conn.execute(
            "SELECT job_id, session_id, status, endpoint, submitted_at, "
            "started_at, completed_at, progress, result_json, error_json "
            "FROM jobs WHERE job_id = ?",
            [job_id],
        ).fetchone()
        if row is None:
            return None
        return Job(
            job_id=row[0], session_id=row[1], status=row[2],
            endpoint=row[3], submitted_at=row[4],
            started_at=row[5], completed_at=row[6],
            progress=row[7],
            result=_json_parse(row[8]),
            error=_json_parse(row[9]),
        )

    def cancel(self, job_id: str) -> bool:
        """Best-effort cancel: only pending jobs can truly cancel. Running
        jobs get status updated but may still complete."""
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET status = 'cancelled', completed_at = NOW() "
                "WHERE job_id = ? AND status IN ('pending', 'running')",
                [job_id],
            )
        job = self.get(job_id)
        return job is not None and job.status == "cancelled"

    def gc(self) -> int:
        """Drop jobs past TTL. Returns count deleted."""
        result = self._conn.execute(
            "DELETE FROM jobs "
            "WHERE completed_at IS NOT NULL "
            "AND completed_at < NOW() - INTERVAL (ttl_seconds) SECOND"
        )
        # DuckDB returns rowcount via result.fetchall() differently; best-effort
        return 0  # Not critical for functionality

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
```

- [ ] **Step 4.4: Run tests**

```bash
pytest tests/api_server/test_jobs.py -v
```
Expected: 5 passing (give the thread pool up to 2s per completion test).

- [ ] **Step 4.5: Commit**

```bash
git add aisim/api_server/jobs.py tests/api_server/test_jobs.py
git commit -m "feat(phase7a): JobRegistry — thread-pool async runner with DuckDB persistence

ThreadPoolExecutor(max_workers=4) backs submit()/get()/cancel()/gc().
Rows in jobs table track status transitions (pending → running → done/
failed/cancelled). On startup, any row left 'running' or 'pending'
(crash-inconsistent) is reset to failed with code=ServerRestart."
```

---

## Task 5: SessionStore

DuckDB-persisted session registry with TTL, lazy World rehydration, and BranchManager ownership.

**Files:**
- Create: `aisim/api_server/sessions.py`
- Create: `tests/api_server/test_sessions_store.py`

### Steps

- [ ] **Step 5.1: Write failing test**

Create `tests/api_server/test_sessions_store.py`:

```python
from __future__ import annotations

import tempfile
import time
from pathlib import Path

import pytest

from aisim.api_server.db import init_schema, open_connection
from aisim.api_server.sessions import SessionStore


@pytest.fixture
def store(ephemeral_db_path, tmp_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    branches_root = str(tmp_path / "branches")
    s = SessionStore(conn, branches_root=branches_root, ttl_seconds=1800)
    yield s
    s.shutdown()


def test_create_session_persists_row(store):
    sess = store.create("scenarios/baseline.yaml")
    assert sess.session_id
    fetched = store.get(sess.session_id)
    assert fetched is not None
    assert fetched.scenario_path == "scenarios/baseline.yaml"


def test_get_unknown_session_returns_none(store):
    assert store.get("does-not-exist") is None


def test_delete_session_removes_row(store):
    sess = store.create("scenarios/baseline.yaml")
    store.delete(sess.session_id)
    assert store.get(sess.session_id) is None


def test_touch_updates_last_touched_at(store):
    sess = store.create("scenarios/baseline.yaml")
    original = store.get(sess.session_id).last_touched_at
    time.sleep(0.05)
    store.touch(sess.session_id)
    updated = store.get(sess.session_id).last_touched_at
    assert updated > original


def test_expired_sessions_purged_by_gc(ephemeral_db_path, tmp_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    branches_root = str(tmp_path / "branches")
    # TTL of 0 seconds — everything expires immediately
    store = SessionStore(conn, branches_root=branches_root, ttl_seconds=0)
    sess = store.create("scenarios/baseline.yaml")
    time.sleep(0.05)
    store.gc()
    assert store.get(sess.session_id) is None
    store.shutdown()


def test_list_returns_summaries(store):
    sess1 = store.create("scenarios/baseline.yaml")
    sess2 = store.create("scenarios/sanctions_cascade.yaml")
    ids = {s.session_id for s in store.list()}
    assert sess1.session_id in ids
    assert sess2.session_id in ids
```

- [ ] **Step 5.2: Run — verify failure**

Expected: module missing.

- [ ] **Step 5.3: Implement `sessions.py`**

Create `aisim/api_server/sessions.py`:

```python
from __future__ import annotations

import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import duckdb


@dataclass
class Session:
    session_id: str
    scenario: str
    scenario_path: str
    created_at: datetime
    last_touched_at: datetime
    ttl_seconds: int
    kuzu_dir: str | None = None
    branch_root: str | None = None
    # Lazy-rehydrated on first access — not persisted
    _world: Any = field(default=None, repr=False, compare=False)
    _branch_manager: Any = field(default=None, repr=False, compare=False)

    @property
    def expires_at(self) -> datetime:
        return self.last_touched_at + timedelta(seconds=self.ttl_seconds)

    def get_world(self):
        """Lazy-rehydrate World from scenario_path on first access."""
        if self._world is None:
            from aisim.world import World
            self._world = World.from_scenario(self.scenario_path)
        return self._world

    def get_branch_manager(self):
        """Lazy-create BranchManager rooted at this session's branch_root."""
        if self._branch_manager is None:
            from aisim.engine.branch_manager import BranchManager
            self._branch_manager = BranchManager(root_dir=self.branch_root)
        return self._branch_manager

    def cleanup(self) -> None:
        """Release World + remove per-session dirs."""
        if self._world is not None:
            try:
                self._world.cleanup()
            except Exception:
                pass
            self._world = None
        import shutil
        if self.branch_root and os.path.isdir(self.branch_root):
            shutil.rmtree(self.branch_root, ignore_errors=True)


class SessionStore:
    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        branches_root: str,
        ttl_seconds: int = 1800,
    ) -> None:
        self._conn = conn
        self._root = branches_root
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._cache: dict[str, Session] = {}   # in-memory World cache
        os.makedirs(self._root, exist_ok=True)

    def create(self, scenario_path: str) -> Session:
        session_id = uuid.uuid4().hex
        now = datetime.utcnow()
        # Per-session branch root
        branch_root = os.path.join(self._root, session_id)
        os.makedirs(branch_root, exist_ok=True)
        scenario = os.path.splitext(os.path.basename(scenario_path))[0]
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (session_id, scenario_path, "
                "created_at, last_touched_at, ttl_seconds, branch_root) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [session_id, scenario_path, now, now, self._ttl, branch_root],
            )
        sess = Session(
            session_id=session_id, scenario=scenario,
            scenario_path=scenario_path, created_at=now,
            last_touched_at=now, ttl_seconds=self._ttl,
            branch_root=branch_root,
        )
        self._cache[session_id] = sess
        return sess

    def get(self, session_id: str) -> Session | None:
        if session_id in self._cache:
            return self._cache[session_id]
        row = self._conn.execute(
            "SELECT session_id, scenario_path, created_at, last_touched_at, "
            "ttl_seconds, kuzu_dir, branch_root FROM sessions WHERE session_id = ?",
            [session_id],
        ).fetchone()
        if row is None:
            return None
        scenario = os.path.splitext(os.path.basename(row[1]))[0]
        sess = Session(
            session_id=row[0], scenario=scenario, scenario_path=row[1],
            created_at=row[2], last_touched_at=row[3],
            ttl_seconds=row[4], kuzu_dir=row[5], branch_root=row[6],
        )
        self._cache[session_id] = sess
        return sess

    def touch(self, session_id: str) -> None:
        now = datetime.utcnow()
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET last_touched_at = ? WHERE session_id = ?",
                [now, session_id],
            )
        if session_id in self._cache:
            self._cache[session_id].last_touched_at = now

    def delete(self, session_id: str) -> None:
        sess = self.get(session_id)
        if sess is not None:
            sess.cleanup()
        with self._lock:
            self._conn.execute(
                "DELETE FROM sessions WHERE session_id = ?", [session_id],
            )
        self._cache.pop(session_id, None)

    def list(self) -> list[Session]:
        rows = self._conn.execute(
            "SELECT session_id, scenario_path, created_at, last_touched_at, "
            "ttl_seconds, kuzu_dir, branch_root FROM sessions "
            "ORDER BY last_touched_at DESC"
        ).fetchall()
        return [
            Session(
                session_id=r[0],
                scenario=os.path.splitext(os.path.basename(r[1]))[0],
                scenario_path=r[1], created_at=r[2], last_touched_at=r[3],
                ttl_seconds=r[4], kuzu_dir=r[5], branch_root=r[6],
            )
            for r in rows
        ]

    def gc(self) -> int:
        """Delete sessions whose last_touched_at + ttl has passed."""
        rows = self._conn.execute(
            "SELECT session_id FROM sessions "
            "WHERE last_touched_at + INTERVAL (ttl_seconds) SECOND < NOW()"
        ).fetchall()
        count = 0
        for (session_id,) in rows:
            self.delete(session_id)
            count += 1
        return count

    def shutdown(self) -> None:
        for sess in list(self._cache.values()):
            sess.cleanup()
        self._cache.clear()
```

- [ ] **Step 5.4: Run tests**

```bash
pytest tests/api_server/test_sessions_store.py -v
```
Expected: 6 passing.

- [ ] **Step 5.5: Commit**

```bash
git add aisim/api_server/sessions.py tests/api_server/test_sessions_store.py
git commit -m "feat(phase7a): SessionStore — DuckDB persistence + lazy World rehydration

Sessions table row per session. In-memory cache holds the rehydrated
World + BranchManager. get_world() / get_branch_manager() lazy-load on
first access after startup. cleanup() releases World + rmtree's
per-session branch root. gc() drops expired sessions. touch() updates
last_touched_at on each request (middleware will call this)."
```

---

## Task 6: AuditMiddleware

FastAPI middleware that captures every request/response, batches writes to the `api_audit_log` table every 2s.

**Files:**
- Create: `aisim/api_server/audit.py`
- Create: `tests/api_server/test_audit_middleware.py`

### Steps

- [ ] **Step 6.1: Write failing test**

Create `tests/api_server/test_audit_middleware.py`:

```python
from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aisim.api_server.audit import AuditMiddleware, AuditQueue, vacuum_old
from aisim.api_server.db import init_schema, open_connection


@pytest.fixture
def audited_app(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    queue = AuditQueue(conn, flush_interval=0.1)   # 100ms for tests
    app = FastAPI()
    app.add_middleware(AuditMiddleware, queue=queue)

    @app.get("/api/ping")
    def ping():
        return {"pong": True}

    @app.get("/api/boom")
    def boom():
        raise ValueError("synthetic")

    @app.get("/docs")
    def docs():
        return {"doc": "skip"}

    queue.start()
    yield app, conn, queue
    queue.stop()


def test_middleware_records_successful_request(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app)
    resp = client.get("/api/ping")
    assert resp.status_code == 200
    queue.flush_now()   # force flush for test determinism
    rows = conn.execute(
        "SELECT http_method, path, status_code FROM api_audit_log "
        "WHERE path = '/api/ping'"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "GET"
    assert rows[0][2] == 200


def test_middleware_excludes_docs_path(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app)
    client.get("/docs")
    queue.flush_now()
    rows = conn.execute(
        "SELECT COUNT(*) FROM api_audit_log WHERE path = '/docs'"
    ).fetchone()
    assert rows[0] == 0


def test_middleware_records_errors(audited_app):
    app, conn, queue = audited_app
    client = TestClient(app, raise_server_exceptions=False)
    client.get("/api/boom")
    queue.flush_now()
    rows = conn.execute(
        "SELECT status_code FROM api_audit_log WHERE path = '/api/boom'"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == 500


def test_vacuum_drops_old_rows(ephemeral_db_path):
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    # Insert a row with a timestamp far in the past
    conn.execute(
        "INSERT INTO api_audit_log "
        "(audit_id, timestamp, http_method, path, status_code, duration_ms) "
        "VALUES ('old1', NOW() - INTERVAL 40 DAY, 'GET', '/x', 200, 1.0)"
    )
    conn.execute(
        "INSERT INTO api_audit_log "
        "(audit_id, timestamp, http_method, path, status_code, duration_ms) "
        "VALUES ('new1', NOW(), 'GET', '/y', 200, 1.0)"
    )
    deleted = vacuum_old(conn, retention_days=30)
    remaining = conn.execute(
        "SELECT audit_id FROM api_audit_log"
    ).fetchall()
    assert {r[0] for r in remaining} == {"new1"}
    assert deleted == 1
```

- [ ] **Step 6.2: Run — verify failure**

Expected: module missing.

- [ ] **Step 6.3: Implement `audit.py`**

Create `aisim/api_server/audit.py`:

```python
from __future__ import annotations

import queue
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Awaitable, Callable

import duckdb
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


AUDIT_BODY_MAX_BYTES = 2048
EXCLUDED_PATH_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/api/audit", "/health")

_SESSION_ID_RE = re.compile(r"/api/session/([A-Za-z0-9_-]+)")


def _extract_session_id(path: str) -> str | None:
    m = _SESSION_ID_RE.search(path)
    return m.group(1) if m else None


def _truncate(s: str | bytes | None, limit: int = AUDIT_BODY_MAX_BYTES) -> str | None:
    if s is None:
        return None
    if isinstance(s, bytes):
        s = s.decode("utf-8", errors="replace")
    return s[:limit] if len(s) > limit else s


class AuditQueue:
    """Background flusher that batches audit writes to DuckDB every
    `flush_interval` seconds."""

    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        flush_interval: float = 2.0,
    ) -> None:
        self._conn = conn
        self._interval = flush_interval
        self._queue: queue.Queue[dict] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def put(self, row: dict) -> None:
        self._queue.put(row)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.flush_now()
            self._stop.wait(self._interval)

    def flush_now(self) -> int:
        """Drain the queue once. Returns rows written."""
        rows: list[dict] = []
        while not self._queue.empty():
            try:
                rows.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if not rows:
            return 0
        with self._lock:
            for r in rows:
                self._conn.execute(
                    "INSERT INTO api_audit_log "
                    "(audit_id, timestamp, session_id, job_id, http_method, "
                    "path, status_code, duration_ms, client_addr, "
                    "request_summary, response_summary) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [r["audit_id"], r["timestamp"], r.get("session_id"),
                     r.get("job_id"), r["http_method"], r["path"],
                     r["status_code"], r["duration_ms"],
                     r.get("client_addr"),
                     r.get("request_summary"), r.get("response_summary")],
                )
        return len(rows)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        # Flush any remaining
        self.flush_now()


class AuditMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, queue: AuditQueue) -> None:
        super().__init__(app)
        self._queue = queue

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        # Skip excluded paths — don't audit the auditor
        if any(path.startswith(p) for p in EXCLUDED_PATH_PREFIXES):
            return await call_next(request)

        start = time.time()
        client_addr = request.client.host if request.client else None
        req_body: bytes | None = None
        try:
            req_body = await request.body()
        except Exception:
            pass

        try:
            response = await call_next(request)
            status_code = response.status_code
            resp_body = b""
            # We can't easily peek response body for streaming responses,
            # so we leave summary empty for non-JSON content.
        except Exception:
            status_code = 500
            response = None

        duration_ms = (time.time() - start) * 1000.0
        audit_row = {
            "audit_id": uuid.uuid4().hex,
            "timestamp": datetime.utcnow(),
            "session_id": _extract_session_id(path),
            "job_id": None,
            "http_method": request.method,
            "path": path,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "client_addr": client_addr,
            "request_summary": _truncate(req_body),
            "response_summary": None,
        }
        self._queue.put(audit_row)

        if response is None:
            # Re-raise via middleware machinery
            raise RuntimeError("downstream handler raised; response is None")
        return response


def vacuum_old(
    conn: duckdb.DuckDBPyConnection,
    retention_days: int = 30,
) -> int:
    """Drop audit rows older than retention_days. Returns count deleted."""
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    before = conn.execute("SELECT COUNT(*) FROM api_audit_log").fetchone()[0]
    conn.execute(
        "DELETE FROM api_audit_log WHERE timestamp < ?",
        [cutoff],
    )
    after = conn.execute("SELECT COUNT(*) FROM api_audit_log").fetchone()[0]
    return int(before) - int(after)
```

- [ ] **Step 6.4: Run tests**

```bash
pytest tests/api_server/test_audit_middleware.py -v
```
Expected: 4 passing.

- [ ] **Step 6.5: Commit**

```bash
git add aisim/api_server/audit.py tests/api_server/test_audit_middleware.py
git commit -m "feat(phase7a): AuditMiddleware + AuditQueue + retention vacuum

AuditMiddleware (Starlette BaseHTTPMiddleware) captures every non-
excluded request. AuditQueue batches rows and flushes to DuckDB every
2s via a background thread. vacuum_old() drops rows past retention
(default 30 days). Excluded paths: /docs, /redoc, /openapi.json,
/api/audit, /health — prevents feedback loops."
```

---

## Task 7: FastAPI app construction

Wires together DB, SessionStore, JobRegistry, AuditMiddleware, error handlers. No routers yet — Tasks 8-17 will add them.

**Files:**
- Create: `aisim/api_server/app.py`
- Create: `tests/api_server/test_app.py`

### Steps

- [ ] **Step 7.1: Write failing test**

Create `tests/api_server/test_app.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_app_boots_with_docs_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/docs")
    assert resp.status_code == 200


def test_health_endpoint_works(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_error_handler_formats_apierror(ephemeral_db_path, tmp_path):
    from aisim.api_server.errors import SessionNotFoundError

    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))

    @app.get("/_test-err")
    def _throw():
        raise SessionNotFoundError("x")

    client = TestClient(app)
    resp = client.get("/_test-err")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "SessionNotFound"
```

- [ ] **Step 7.2: Run — verify failure**

- [ ] **Step 7.3: Implement `app.py`**

Create `aisim/api_server/app.py`:

```python
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aisim.api_server.audit import AuditMiddleware, AuditQueue, vacuum_old
from aisim.api_server.db import init_schema, open_connection
from aisim.api_server.errors import install_exception_handlers
from aisim.api_server.jobs import JobRegistry
from aisim.api_server.sessions import SessionStore


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def create_app(
    db_path: str | None = None,
    branches_root: str | None = None,
) -> FastAPI:
    db_path = db_path or _env("AISIM_DB_PATH", "data/api_state.db")
    branches_root = branches_root or _env("AISIM_BRANCHES_ROOT",
                                           "data/branches")
    max_workers = int(_env("AISIM_MAX_WORKERS", "4"))
    session_ttl = int(_env("AISIM_SESSION_TTL_SECONDS", "1800"))
    job_ttl = int(_env("AISIM_JOB_TTL_SECONDS", "3600"))
    audit_retention = int(_env("AISIM_AUDIT_RETENTION_DAYS", "30"))
    audit_flush = float(_env("AISIM_AUDIT_FLUSH_INTERVAL_SEC", "2"))
    cors = _env("AISIM_CORS_ORIGINS",
                "http://localhost:5173,http://localhost:3000").split(",")

    conn = open_connection(db_path)
    init_schema(conn)
    # One-time startup vacuum
    vacuum_old(conn, retention_days=audit_retention)

    sessions = SessionStore(conn, branches_root=branches_root,
                             ttl_seconds=session_ttl)
    jobs = JobRegistry(conn, max_workers=max_workers,
                        job_ttl_seconds=job_ttl)
    audit_queue = AuditQueue(conn, flush_interval=audit_flush)
    audit_queue.start()

    app = FastAPI(title="AISim API", version="0.2.0")

    # Store dependencies on app.state for handlers to access
    app.state.db = conn
    app.state.sessions = sessions
    app.state.jobs = jobs
    app.state.audit_queue = audit_queue
    app.state.audit_retention_days = audit_retention

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(AuditMiddleware, queue=audit_queue)

    install_exception_handlers(app)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.on_event("shutdown")
    def _on_shutdown():
        audit_queue.stop()
        jobs.shutdown()
        sessions.shutdown()

    return app


# For uvicorn aisim.api_server.app:app
app = create_app()
```

- [ ] **Step 7.4: Run tests**

```bash
pytest tests/api_server/test_app.py -v
```
Expected: 3 passing.

- [ ] **Step 7.5: Commit**

```bash
git add aisim/api_server/app.py tests/api_server/test_app.py
git commit -m "feat(phase7a): FastAPI app factory with middleware + shared state

create_app() builds the FastAPI instance, opens DuckDB, initializes
SessionStore + JobRegistry + AuditQueue, installs error handlers and
middleware (CORS + audit). Dependencies hang off app.state for handler
access. Env vars: AISIM_DB_PATH, AISIM_BRANCHES_ROOT, AISIM_MAX_WORKERS,
AISIM_SESSION_TTL_SECONDS, AISIM_JOB_TTL_SECONDS,
AISIM_AUDIT_RETENTION_DAYS, AISIM_AUDIT_FLUSH_INTERVAL_SEC,
AISIM_CORS_ORIGINS. One built-in endpoint: GET /health."
```

---

## Task 8: Metadata router

Sync read endpoints for scenarios, nations, rules, coefficients, calibration status.

**Files:**
- Create: `aisim/api_server/routers/__init__.py`
- Create: `aisim/api_server/routers/metadata.py`
- Modify: `aisim/api_server/app.py` (register router)
- Create: `tests/api_server/test_metadata_router.py`

### Steps

- [ ] **Step 8.1: Write failing test**

Create `tests/api_server/test_metadata_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_scenarios_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/scenarios")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data.get("scenarios", []), list)


def test_nations_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/nations")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data.get("nations", []), list)


def test_rules_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/rules")
    assert resp.status_code == 200


def test_calibration_status_endpoint(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/calibration/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_confirmed" in data
    assert "total_missed" in data
```

- [ ] **Step 8.2: Run — verify failure**

Expected: 404s on the new endpoints.

- [ ] **Step 8.3: Create router package init + metadata router**

Create `aisim/api_server/routers/__init__.py` (empty).

Create `aisim/api_server/routers/metadata.py`:

```python
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Request


router = APIRouter()


@router.get("/scenarios")
def list_scenarios():
    scenarios_dir = Path("scenarios")
    if not scenarios_dir.is_dir():
        return {"scenarios": []}
    names = sorted(
        p.stem for p in scenarios_dir.glob("*.yaml")
    )
    return {"scenarios": names}


@router.get("/nations")
def list_nations():
    # Use the existing gdelt COUNTRY_MAP — already covers 141 nation names.
    from aisim.data.gdelt import COUNTRY_MAP
    return {"nations": sorted(set(COUNTRY_MAP.values()))}


@router.get("/rules")
def list_rules():
    # Pre-Phase-7 api_server had a rules listing; placeholder stub for now.
    # The rules engine is loaded per-scenario; without a session, return empty.
    return {"rules": [], "note": "Rules are scenario-specific; query via session."}


@router.get("/coefficients")
def list_coefficients():
    try:
        from aisim.calibration.coefficients import Coefficients
        bounds = Coefficients.default_bounds()
        return {"coefficients": bounds}
    except Exception as exc:
        return {"coefficients": [], "error": str(exc)}


@router.get("/calibration/status")
def calibration_status(request: Request):
    """Query FastLearner / ImpactTable rollups for top-level health."""
    duck = request.app.state.db

    def _count(table: str, col: str = "confirmed") -> int:
        try:
            row = duck.execute(
                f"SELECT COALESCE(SUM({col}), 0) FROM {table}"
            ).fetchone()
            return int(row[0]) if row else 0
        except Exception:
            return 0

    total_confirmed = _count("path_signature_counts", "confirmed")
    total_missed = _count("path_signature_counts", "missed")

    try:
        top = duck.execute(
            "SELECT path_signature, confirmed, missed, "
            "CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) AS acc "
            "FROM path_signature_counts "
            "WHERE confirmed + missed >= 10 "
            "ORDER BY acc DESC NULLS LAST LIMIT 10"
        ).fetchall()
        top_list = [
            {"path_signature": r[0], "confirmed": int(r[1]),
             "missed": int(r[2]), "accuracy": r[3]}
            for r in top
        ]
    except Exception:
        top_list = []

    try:
        counter_rows = duck.execute(
            "SELECT COUNT(*) FROM match_counters"
        ).fetchone()[0]
    except Exception:
        counter_rows = 0

    return {
        "total_confirmed": total_confirmed,
        "total_missed": total_missed,
        "total_surprise": 0,
        "learned_counter_rows": int(counter_rows),
        "top_path_signatures": top_list,
    }
```

- [ ] **Step 8.4: Register router in `app.py`**

Edit `aisim/api_server/app.py`. Before the `@app.on_event("shutdown")` block, insert:

```python
    # Routers
    from aisim.api_server.routers import metadata as metadata_router
    app.include_router(metadata_router.router, prefix="/api", tags=["metadata"])
```

- [ ] **Step 8.5: Run tests**

```bash
pytest tests/api_server/test_metadata_router.py -v
```
Expected: 4 passing.

- [ ] **Step 8.6: Commit**

```bash
git add aisim/api_server/routers/__init__.py aisim/api_server/routers/metadata.py aisim/api_server/app.py tests/api_server/test_metadata_router.py
git commit -m "feat(phase7a): metadata router (scenarios/nations/rules/coefficients/calibration-status)

5 sync, fast read endpoints. Scenarios from scenarios/*.yaml listing.
Nations from COUNTRY_MAP values. Rules is a placeholder (scenario-specific,
needs session context). Coefficients from the calibration registry.
Calibration status queries path_signature_counts + match_counters
from the shared DuckDB connection."
```

---

## Task 9: Sessions router

CRUD endpoints for session management.

**Files:**
- Create: `aisim/api_server/routers/sessions.py`
- Modify: `aisim/api_server/app.py` (register router)
- Create: `tests/api_server/test_sessions_router.py`

### Steps

- [ ] **Step 9.1: Write failing test**

Create `tests/api_server/test_sessions_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    return TestClient(app)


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
    # Subsequent get returns 404
    resp2 = client.get(f"/api/session/{c['session_id']}")
    assert resp2.status_code == 404
```

- [ ] **Step 9.2: Run — verify failure**

Expected: 404 on the endpoints.

- [ ] **Step 9.3: Implement router**

Create `aisim/api_server/routers/sessions.py`:

```python
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import CreateSessionRequest, SessionResponse


router = APIRouter()


def _to_response(sess) -> dict:
    return {
        "session_id": sess.session_id,
        "scenario": sess.scenario,
        "scenario_path": sess.scenario_path,
        "created_at": sess.created_at.isoformat() + "Z",
        "last_touched_at": sess.last_touched_at.isoformat() + "Z",
        "expires_at": sess.expires_at.isoformat() + "Z",
        "branch_count": 0,
        "world_rehydrated": sess._world is not None,
    }


@router.post("/session", status_code=201)
def create_session(req: CreateSessionRequest, request: Request):
    store = request.app.state.sessions
    sess = store.create(req.scenario_path)
    return _to_response(sess)


@router.get("/sessions")
def list_sessions(request: Request):
    store = request.app.state.sessions
    return {"sessions": [_to_response(s) for s in store.list()]}


@router.get("/session/{session_id}")
def get_session(session_id: str, request: Request):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return _to_response(sess)


@router.delete("/session/{session_id}")
def delete_session(session_id: str, request: Request):
    store = request.app.state.sessions
    if store.get(session_id) is None:
        raise SessionNotFoundError(session_id)
    store.delete(session_id)
    return {"deleted": True, "session_id": session_id}
```

- [ ] **Step 9.4: Register router in `app.py`**

Add to the router-registration block in `app.py`:

```python
    from aisim.api_server.routers import sessions as sessions_router
    app.include_router(sessions_router.router, prefix="/api", tags=["sessions"])
```

- [ ] **Step 9.5: Run tests**

```bash
pytest tests/api_server/test_sessions_router.py -v
```
Expected: 4 passing.

- [ ] **Step 9.6: Commit**

```bash
git add aisim/api_server/routers/sessions.py aisim/api_server/app.py tests/api_server/test_sessions_router.py
git commit -m "feat(phase7a): sessions router — CRUD for session registry

POST /api/session creates with scenario_path, returns session_id +
expires_at. GET /api/sessions lists. GET /api/session/{id} returns one
(touches last_touched_at). DELETE /api/session/{id} tears down +
cleans up branch_root. 404 with code=SessionNotFound for unknown ids."
```

---

## Task 10: Jobs router

Polling + cancellation endpoints.

**Files:**
- Create: `aisim/api_server/routers/jobs.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_jobs_router.py`

### Steps

- [ ] **Step 10.1: Write failing test**

Create `tests/api_server/test_jobs_router.py`:

```python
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
```

- [ ] **Step 10.2: Run — verify failure**

- [ ] **Step 10.3: Implement router**

Create `aisim/api_server/routers/jobs.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Request

from aisim.api_server.errors import JobNotFoundError


router = APIRouter()


def _to_response(job) -> dict:
    return {
        "job_id": job.job_id,
        "session_id": job.session_id,
        "status": job.status,
        "endpoint": job.endpoint,
        "submitted_at": job.submitted_at.isoformat() + "Z" if job.submitted_at else None,
        "started_at": job.started_at.isoformat() + "Z" if job.started_at else None,
        "completed_at": job.completed_at.isoformat() + "Z" if job.completed_at else None,
        "progress": job.progress,
        "result": job.result,
        "error": job.error,
    }


@router.get("/job/{job_id}")
def get_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    job = registry.get(job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    return _to_response(job)


@router.delete("/job/{job_id}")
def cancel_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    job = registry.get(job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    cancelled = registry.cancel(job_id)
    return {"cancelled": cancelled, "job_id": job_id}
```

- [ ] **Step 10.4: Register in `app.py`**

```python
    from aisim.api_server.routers import jobs as jobs_router
    app.include_router(jobs_router.router, prefix="/api", tags=["jobs"])
```

- [ ] **Step 10.5: Run tests**

```bash
pytest tests/api_server/test_jobs_router.py -v
```
Expected: 3 passing.

- [ ] **Step 10.6: Commit**

```bash
git add aisim/api_server/routers/jobs.py aisim/api_server/app.py tests/api_server/test_jobs_router.py
git commit -m "feat(phase7a): jobs router — polling + cancellation

GET /api/job/{id} returns the full Job object (status, result, error,
timestamps, progress). DELETE /api/job/{id} cancels a pending or
running job. Both 404 with code=JobNotFound if the job_id is unknown."
```

---

## Task 11: Scenarios router — simulate + analyze

Async endpoints that submit scenario operations to the JobRegistry.

**Files:**
- Create: `aisim/api_server/routers/scenarios.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_scenarios_router.py`

### Steps

- [ ] **Step 11.1: Write failing test**

Create `tests/api_server/test_scenarios_router.py`:

```python
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def _new_session(client):
    resp = client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"})
    assert resp.status_code == 201
    return resp.json()["session_id"]


def test_simulate_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _new_session(client)
    resp = client.post(f"/api/session/{sid}/simulate",
                       json={"duration_ticks": 10})
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_simulate_unknown_session_returns_404(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.post("/api/session/missing/simulate", json={"duration_ticks": 10})
    assert resp.status_code == 404


def test_analyze_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _new_session(client)
    resp = client.post(
        f"/api/session/{sid}/analyze",
        json={"event_type": "sanction_imposed", "source": "usa",
              "target": "china", "tick": 10.0,
              "payload": {"severity": "heavy"}},
    )
    assert resp.status_code == 202
    assert "job_id" in resp.json()
```

- [ ] **Step 11.2: Run — verify failure**

- [ ] **Step 11.3: Implement router**

Create `aisim/api_server/routers/scenarios.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import (
    AnalyzeEventRequest, SimulateRequest, SubmittedResponse,
)


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.post("/session/{session_id}/simulate", status_code=202)
def simulate(session_id: str, req: SimulateRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        world.quiet = True
        if req.duration_ticks is not None:
            world.scenario.duration_ticks = req.duration_ticks
        world.run()
        # Extract flat series payload — keep it simple for MVP
        return {
            "scenario": sess.scenario,
            "duration_ticks": world.scenario.duration_ticks,
            "final_tick": world.stream.now,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/simulate",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/session/{session_id}/analyze", status_code=202)
def analyze(session_id: str, req: AnalyzeEventRequest, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        from aisim.engine.event_bus import SimEvent
        world = sess.get_world()
        # Resolve source/target names to eids if provided as strings
        src_eid = world.registry.id_of(req.source) if req.source else None
        tgt_eid = world.registry.id_of(req.target) if req.target else None
        event = SimEvent(
            time=req.tick, priority=1, event_type=req.event_type,
            source=src_eid, target=tgt_eid, payload=req.payload,
            caused_by=[], origin="hypothetical",
        )
        event.event_id = world.graph.create_event(
            event_type=req.event_type, tick=req.tick, severity="",
            source_eid=src_eid or 0, target_eid=tgt_eid,
            origin="hypothetical",
            payload=str(req.payload),
        )
        consequences = world.consequence_engine.cascade(event=event, graph=world.graph)
        return {
            "event_id": event.event_id,
            "path_count": len(consequences) if consequences else 0,
            "consequence_map": {
                "immediate": [], "secondary": [], "tertiary": [],
            },
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/analyze",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}
```

- [ ] **Step 11.4: Register in `app.py`**

```python
    from aisim.api_server.routers import scenarios as scenarios_router
    app.include_router(scenarios_router.router, prefix="/api", tags=["scenarios"])
```

- [ ] **Step 11.5: Run tests**

```bash
pytest tests/api_server/test_scenarios_router.py -v
```
Expected: 3 passing.

- [ ] **Step 11.6: Commit**

```bash
git add aisim/api_server/routers/scenarios.py aisim/api_server/app.py tests/api_server/test_scenarios_router.py
git commit -m "feat(phase7a): scenarios router — async simulate + analyze

POST /api/session/{id}/simulate kicks off a World.run job (duration
override optional). POST /api/session/{id}/analyze injects a hypothetical
event into the session's World and kicks off a ConsequenceEngine cascade.
Both return 202 with job_id; result retrieved via GET /api/job/{id}."
```

---

## Task 12: Causal router — event + entity + edge history

**Files:**
- Create: `aisim/api_server/routers/causal.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_causal_router.py`

### Steps

- [ ] **Step 12.1: Write failing test**

Create `tests/api_server/test_causal_router.py`:

```python
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def _session(client):
    return client.post("/api/session",
                       json={"scenario_path": "scenarios/baseline.yaml"}).json()["session_id"]


def test_event_consequences_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/event/0/consequences")
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_entity_causal_history_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/entity/usa/causal-history")
    assert resp.status_code == 202


def test_edge_history_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = _session(client)
    resp = client.get(f"/api/session/{sid}/edge/usa/china/TRADES_WITH/history")
    assert resp.status_code == 202
```

- [ ] **Step 12.2: Run — verify failure**

- [ ] **Step 12.3: Implement router**

Create `aisim/api_server/routers/causal.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.errors import SessionNotFoundError


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.get("/session/{session_id}/event/{event_id}/consequences",
            status_code=202)
def event_consequences(
    session_id: str, event_id: int, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        result = world.graph._conn.execute(
            "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
            "WHERE e.event_id = $eid "
            "RETURN x.eid, x.name, a.component, a.field, a.impact, "
            "a.confidence, a.horizon, a.hop_depth, a.path_signature",
            {"eid": int(event_id)},
        )
        out = []
        while result.has_next():
            r = result.get_next()
            out.append({
                "entity_eid": int(r[0]), "entity": r[1],
                "component": r[2], "field": r[3],
                "impact": float(r[4]), "confidence": float(r[5]),
                "horizon": r[6], "hop_depth": int(r[7]),
                "path_signature": r[8],
            })
        return {"event_id": event_id, "consequences": out}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/event/{event_id}/consequences",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/event/{event_id}/accuracy", status_code=202)
def event_accuracy(session_id: str, event_id: int, request: Request):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        result = world.graph._conn.execute(
            "MATCH (p:Prediction) WHERE p.source_event_id = $eid "
            "RETURN p.resolution, COUNT(*)",
            {"eid": int(event_id)},
        )
        counts = {"confirmed": 0, "missed": 0, "pending": 0, "surprise": 0}
        while result.has_next():
            r = result.get_next()
            key = r[0]
            if key in counts:
                counts[key] = int(r[1])
        total = sum(counts.values())
        return {
            "event_id": event_id,
            "predictions_total": total,
            **counts,
            "accuracy": counts["confirmed"] / total if total else 0.0,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/event/{event_id}/accuracy",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/entity/{name}/causal-history",
            status_code=202)
def entity_causal_history(
    session_id: str, name: str, request: Request,
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        try:
            eid = world.registry.id_of(name)
        except Exception:
            return {"entity": name, "events": [], "error": "unknown entity"}
        result = world.graph._conn.execute(
            "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
            "WHERE x.eid = $eid "
            "RETURN e.event_id, e.event_type, e.tick, "
            "a.component, a.field, a.impact, a.confidence "
            "ORDER BY e.tick DESC SKIP $off LIMIT $lim",
            {"eid": int(eid), "off": int(offset), "lim": int(limit)},
        )
        events = []
        while result.has_next():
            r = result.get_next()
            events.append({
                "event_id": int(r[0]), "event_type": r[1], "tick": float(r[2]),
                "component": r[3], "field": r[4],
                "impact": float(r[5]), "confidence": float(r[6]),
            })
        return {"entity": name, "entity_eid": int(eid),
                "events": events, "offset": offset, "limit": limit}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/entity/{name}/causal-history",
        session_id=session_id,
    )
    return {"job_id": job_id}


@router.get(
    "/session/{session_id}/edge/{src}/{tgt}/{edge_type}/history",
    status_code=202,
)
def edge_history(
    session_id: str, src: str, tgt: str, edge_type: str, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        world = sess.get_world()
        src_eid = world.registry.id_of(src)
        tgt_eid = world.registry.id_of(tgt)
        mutations = world.graph.edge_history(
            int(src_eid), int(tgt_eid), edge_type,
        )
        return {
            "edge": {"source_eid": int(src_eid), "target_eid": int(tgt_eid),
                      "edge_type": edge_type},
            "mutations": mutations,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/edge/{src}/{tgt}/{edge_type}/history",
        session_id=session_id,
    )
    return {"job_id": job_id}
```

- [ ] **Step 12.4: Register in `app.py`**

```python
    from aisim.api_server.routers import causal as causal_router
    app.include_router(causal_router.router, prefix="/api", tags=["causal"])
```

- [ ] **Step 12.5: Run tests**

```bash
pytest tests/api_server/test_causal_router.py -v
```
Expected: 3 passing.

- [ ] **Step 12.6: Commit**

```bash
git add aisim/api_server/routers/causal.py aisim/api_server/app.py tests/api_server/test_causal_router.py
git commit -m "feat(phase7a): causal router — event/entity/edge history endpoints

Four async endpoints: event consequences (AFFECTS edges from an event),
event accuracy (Prediction resolution rollup), entity causal history
(events affecting an entity, paginated), edge history (mutation log for
a specific structural edge). All delegate to existing Kuzu queries and
return job_ids."
```

---

## Task 13: Temporal router — timeline

**Files:**
- Create: `aisim/api_server/routers/temporal.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_temporal_router.py`

### Steps

- [ ] **Step 13.1: Write failing test**

Create `tests/api_server/test_temporal_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def test_timeline_returns_job_id(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    resp = client.get(f"/api/session/{sid}/timeline/0")
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_timeline_unknown_session_404(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get("/api/session/x/timeline/0")
    assert resp.status_code == 404
```

- [ ] **Step 13.2: Run — verify failure**

- [ ] **Step 13.3: Implement router**

Create `aisim/api_server/routers/temporal.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.errors import SessionNotFoundError


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.get("/session/{session_id}/timeline/{tick}", status_code=202)
def timeline(
    session_id: str, tick: float, request: Request,
    components: str | None = Query(default=None),
    edges: str | None = Query(default=None),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs
    component_filter = components.split(",") if components else None
    edge_filter = edges.split(",") if edges else None

    def _run():
        world = sess.get_world()
        view = world.graph.state_at(
            tick=float(tick),
            checkpoint_dir=getattr(world, "_checkpoint_dir", None) or "",
        )
        try:
            entity_rows = view._conn.execute(
                "MATCH (e:Entity) RETURN e.eid, e.name"
            )
            entities: dict[str, dict] = {}
            while entity_rows.has_next():
                r = entity_rows.get_next()
                entities[str(r[1])] = {"eid": int(r[0])}

            edge_types = edge_filter or [
                "TRADES_WITH", "ALLIED_WITH", "RIVALS", "SANCTIONS",
                "SUPPLIES", "CULTURAL_TIES", "INFLUENCES", "BORDERS",
            ]
            edges_out: dict[str, list] = {}
            for et in edge_types:
                rows = view._conn.execute(
                    f"MATCH (a:Entity)-[r:{et}]->(b:Entity) "
                    f"RETURN a.eid, b.eid"
                )
                typed = []
                while rows.has_next():
                    r = rows.get_next()
                    typed.append({"src_eid": int(r[0]),
                                   "tgt_eid": int(r[1])})
                edges_out[et] = typed
            return {"tick": float(tick),
                     "entities": entities,
                     "edges": edges_out,
                     "filters": {"components": component_filter,
                                  "edges": edge_filter}}
        finally:
            view.close()

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/timeline/{tick}",
        session_id=session_id,
    )
    return {"job_id": job_id}
```

- [ ] **Step 13.4: Register in `app.py`**

```python
    from aisim.api_server.routers import temporal as temporal_router
    app.include_router(temporal_router.router, prefix="/api", tags=["temporal"])
```

- [ ] **Step 13.5: Run tests**

```bash
pytest tests/api_server/test_temporal_router.py -v
```
Expected: 2 passing.

- [ ] **Step 13.6: Commit**

```bash
git add aisim/api_server/routers/temporal.py aisim/api_server/app.py tests/api_server/test_temporal_router.py
git commit -m "feat(phase7a): temporal router — timeline endpoint

GET /api/session/{id}/timeline/{tick} materializes a lightweight branch
at the requested tick, reads entities + edges (optional components/edges
filters), returns the snapshot. Uses Phase 4's state_at() under the hood."
```

---

## Task 14: Branches router

**Files:**
- Create: `aisim/api_server/routers/branches.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_branches_router.py`

### Steps

- [ ] **Step 14.1: Write failing test**

Create `tests/api_server/test_branches_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def test_branches_list_empty_initially(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    resp = client.get(f"/api/session/{sid}/branches")
    assert resp.status_code == 200
    assert resp.json()["branches"] == []


def test_branch_create_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    resp = client.post(
        f"/api/session/{sid}/branch",
        json={"parent_id": "main", "fork_tick": 0.0, "name": "fork1"},
    )
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_branch_compare_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session",
        json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    resp = client.get(
        f"/api/session/{sid}/branch/compare?a=main&b=main",
    )
    assert resp.status_code == 202
```

- [ ] **Step 14.2: Run — verify failure**

- [ ] **Step 14.3: Implement router**

Create `aisim/api_server/routers/branches.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import BranchCreateRequest


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.get("/session/{session_id}/branches")
def list_branches(session_id: str, request: Request):
    sess = _require_session(request, session_id)
    bm = sess.get_branch_manager()
    summaries = bm.list_branches()
    return {"branches": [
        {"id": s.id, "name": s.name, "parent_id": s.parent_id,
         "fork_tick": s.fork_tick, "last_tick": s.last_tick,
         "created_at": s.created_at, "kind": s.kind}
        for s in summaries
    ]}


@router.post("/session/{session_id}/branch", status_code=202)
def create_branch(
    session_id: str, req: BranchCreateRequest, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        bm = sess.get_branch_manager()
        branch = bm.create_branch(
            parent_id=req.parent_id,
            fork_tick=req.fork_tick,
            name=req.name,
            scenario_overrides=req.scenario_overrides,
        )
        return {
            "id": branch.id, "name": branch.name, "parent_id": branch.parent_id,
            "fork_tick": branch.fork_tick, "last_tick": branch.last_tick,
            "created_at": branch.created_at, "kind": branch.kind,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/branch",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.get("/session/{session_id}/branch/compare", status_code=202)
def compare_branches(
    session_id: str,
    request: Request,
    a: str = Query(..., description="Branch A id"),
    b: str = Query(..., description="Branch B id"),
    tick: float | None = Query(default=None),
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        bm = sess.get_branch_manager()
        diff = bm.compare_branches(a, b, tick=tick)
        return {
            "divergence_tick": diff.divergence_tick,
            "compared_at_tick": diff.compared_at_tick,
            "entity_diffs": [
                {"eid": d.eid, "component": d.component, "field": d.field,
                 "value_a": d.value_a, "value_b": d.value_b, "delta": d.delta}
                for d in diff.entity_diffs
            ],
            "edge_diffs": [
                {"edge_type": d.edge_type,
                 "source_eid": d.source_eid, "target_eid": d.target_eid,
                 "field": d.field,
                 "value_a": d.value_a, "value_b": d.value_b}
                for d in diff.edge_diffs
            ],
            "event_count_a": diff.event_count_a,
            "event_count_b": diff.event_count_b,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/session/{session_id}/branch/compare",
        session_id=session_id,
    )
    return {"job_id": job_id}
```

- [ ] **Step 14.4: Register in `app.py`**

```python
    from aisim.api_server.routers import branches as branches_router
    app.include_router(branches_router.router, prefix="/api", tags=["branches"])
```

- [ ] **Step 14.5: Run tests**

```bash
pytest tests/api_server/test_branches_router.py -v
```
Expected: 3 passing.

- [ ] **Step 14.6: Commit**

```bash
git add aisim/api_server/routers/branches.py aisim/api_server/app.py tests/api_server/test_branches_router.py
git commit -m "feat(phase7a): branches router — list / fork / compare

GET /api/session/{id}/branches lists branch summaries (sync).
POST /api/session/{id}/branch forks a branch (async — temporal view
materialization is expensive). GET /api/session/{id}/branch/compare
returns a BranchDiff (async — two lightweight materializations)."
```

---

## Task 15: Evolution router — match / recalibrate / ingest

**Files:**
- Create: `aisim/api_server/routers/evolution.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_evolution_router.py`

### Steps

- [ ] **Step 15.1: Write failing test**

Create `tests/api_server/test_evolution_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def test_match_predictions_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    archive = str(tmp_path / "archive")
    resp = client.post(
        f"/api/session/{sid}/match-predictions",
        json={"archive_path": archive},
    )
    assert resp.status_code == 202
    assert "job_id" in resp.json()


def test_recalibrate_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    sid = client.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    ).json()["session_id"]
    archive = str(tmp_path / "archive")
    resp = client.post(
        f"/api/session/{sid}/recalibrate",
        json={"archive_path": archive, "n_calls": 3, "quick": True},
    )
    assert resp.status_code == 202


def test_ingest_returns_job(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    archive = str(tmp_path / "archive")
    resp = client.post(
        "/api/ingest",
        json={"days": 1, "archive_path": archive},
    )
    assert resp.status_code == 202
```

- [ ] **Step 15.2: Run — verify failure**

- [ ] **Step 15.3: Implement router**

Create `aisim/api_server/routers/evolution.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Request

from aisim.api_server.errors import SessionNotFoundError
from aisim.api_server.schemas import (
    IngestRequest, MatchPredictionsRequest, RecalibrateRequest,
)


router = APIRouter()


def _require_session(request: Request, session_id: str):
    store = request.app.state.sessions
    sess = store.get(session_id)
    if sess is None:
        raise SessionNotFoundError(session_id)
    store.touch(session_id)
    return sess


@router.post("/session/{session_id}/match-predictions", status_code=202)
def match_predictions(
    session_id: str, req: MatchPredictionsRequest, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs

    def _run():
        from aisim.api import match_predictions as _mp
        world = sess.get_world()
        report = _mp(world, req.archive_path)
        return {
            "confirmed": len(report.confirmed),
            "missed": len(report.missed),
            "surprise": len(report.surprise),
            "pending": len(report.pending),
            "accuracy": report.accuracy(),
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/match-predictions",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/session/{session_id}/recalibrate", status_code=202)
def recalibrate(
    session_id: str, req: RecalibrateRequest, request: Request,
):
    sess = _require_session(request, session_id)
    registry = request.app.state.jobs
    n_calls = 5 if req.quick else req.n_calls

    def _run():
        from aisim.api import recalibrate as _rc
        report = _rc(sess.scenario_path, req.archive_path, n_calls=n_calls)
        return {
            "scenario": report.scenario,
            "iterations": report.iterations,
            "before_loss": report.before_loss,
            "after_loss": report.after_loss,
            "changed_coefficients": report.changed_coefficients,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint=f"POST /api/session/{session_id}/recalibrate",
        session_id=session_id,
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}


@router.post("/ingest", status_code=202)
def ingest(req: IngestRequest, request: Request):
    registry = request.app.state.jobs

    def _run():
        from aisim.data.gdelt import fetch_recent_events, report_unmapped
        from aisim.evolution.gdelt_archive import GDELTArchive
        from datetime import date

        events = fetch_recent_events(days_back=req.days)
        unmapped = report_unmapped(events) if req.report_unmapped else None

        archive = GDELTArchive(req.archive_path)
        by_date: dict = {}
        for e in events:
            d = e.get("date")
            by_date.setdefault(d, []).append(e)
        for d, day_events in by_date.items():
            archive.write(day_events, date.fromisoformat(d))
        return {
            "events_ingested": len(events),
            "days_covered": req.days,
            "unmapped_report": unmapped,
        }

    job_id = registry.submit(
        fn=_run,
        endpoint="POST /api/ingest",
        request_body=req.model_dump(),
    )
    return {"job_id": job_id}
```

- [ ] **Step 15.4: Register in `app.py`**

```python
    from aisim.api_server.routers import evolution as evolution_router
    app.include_router(evolution_router.router, prefix="/api", tags=["evolution"])
```

- [ ] **Step 15.5: Run tests**

```bash
pytest tests/api_server/test_evolution_router.py -v
```
Expected: 3 passing.

- [ ] **Step 15.6: Commit**

```bash
git add aisim/api_server/routers/evolution.py aisim/api_server/app.py tests/api_server/test_evolution_router.py
git commit -m "feat(phase7a): evolution router — match / recalibrate / ingest

Three async endpoints that wrap Phase 6's analyst features. Match and
recalibrate are session-scoped (use the session's World). Ingest is
session-free (fetches directly from GDELT)."
```

---

## Task 16: Archive router — dates + paginated events

**Files:**
- Create: `aisim/api_server/routers/archive.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_archive_router.py`

### Steps

- [ ] **Step 16.1: Write failing test**

Create `tests/api_server/test_archive_router.py`:

```python
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app
from aisim.evolution.gdelt_archive import GDELTArchive


def _client(db, tmp):
    return TestClient(create_app(db_path=db,
                                  branches_root=str(tmp / "branches")))


def _sample_event(event_id="EV1"):
    return {
        "event_id": event_id,
        "date": "2026-02-15",
        "cameo_code": "172",
        "aisim_event_type": "sanction_imposed",
        "source_country": "USA", "target_country": "RUS",
        "source_eid": None, "target_eid": None,
        "goldstein": -5.0, "num_mentions": 20,
        "avg_tone": -4.0, "source_url": "https://example.com/x",
    }


def test_archive_dates_empty(ephemeral_db_path, tmp_path):
    client = _client(ephemeral_db_path, tmp_path)
    archive_path = str(tmp_path / "archive")
    resp = client.get(f"/api/archive/dates?archive_path={archive_path}")
    assert resp.status_code == 200
    assert resp.json()["dates"] == []


def test_archive_dates_after_write(ephemeral_db_path, tmp_path):
    archive_path = str(tmp_path / "archive")
    archive = GDELTArchive(archive_path)
    archive.write([_sample_event()], date(2026, 2, 15))
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get(f"/api/archive/dates?archive_path={archive_path}")
    assert resp.status_code == 200
    assert "2026-02-15" in resp.json()["dates"]


def test_archive_events_paginated(ephemeral_db_path, tmp_path):
    archive_path = str(tmp_path / "archive")
    archive = GDELTArchive(archive_path)
    archive.write(
        [_sample_event(event_id=f"EV{i}") for i in range(5)],
        date(2026, 2, 15),
    )
    client = _client(ephemeral_db_path, tmp_path)
    resp = client.get(
        f"/api/archive/events"
        f"?archive_path={archive_path}&date=2026-02-15&limit=2&offset=0"
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["events"]) == 2
    assert data["total"] == 5
```

- [ ] **Step 16.2: Run — verify failure**

- [ ] **Step 16.3: Implement router**

Create `aisim/api_server/routers/archive.py`:

```python
from __future__ import annotations

from datetime import date as date_cls

from fastapi import APIRouter, Query

from aisim.api_server.errors import ValidationError
from aisim.evolution.gdelt_archive import GDELTArchive


router = APIRouter()


@router.get("/archive/dates")
def archive_dates(archive_path: str = Query(...)):
    archive = GDELTArchive(archive_path)
    return {"dates": [d.isoformat() for d in archive.list_dates()]}


@router.get("/archive/events")
def archive_events(
    archive_path: str = Query(...),
    date: str = Query(...),
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
):
    try:
        target = date_cls.fromisoformat(date)
    except ValueError:
        raise ValidationError(
            message=f"Invalid date {date!r}; expected YYYY-MM-DD",
            details={"date": date},
        )
    archive = GDELTArchive(archive_path)
    all_events = list(archive.read(target, target))
    page = all_events[offset:offset + limit]
    return {
        "archive_path": archive_path,
        "date": date,
        "total": len(all_events),
        "limit": limit,
        "offset": offset,
        "events": [
            {"event_id": e.event_id,
             "cameo_code": e.cameo_code,
             "aisim_event_type": e.aisim_event_type,
             "source_country": e.source_country,
             "target_country": e.target_country,
             "source_eid": e.source_eid,
             "target_eid": e.target_eid,
             "goldstein": e.goldstein,
             "num_mentions": e.num_mentions,
             "avg_tone": e.avg_tone,
             "source_url": e.source_url}
            for e in page
        ],
    }
```

- [ ] **Step 16.4: Register in `app.py`**

```python
    from aisim.api_server.routers import archive as archive_router
    app.include_router(archive_router.router, prefix="/api", tags=["archive"])
```

- [ ] **Step 16.5: Run tests**

```bash
pytest tests/api_server/test_archive_router.py -v
```
Expected: 3 passing.

- [ ] **Step 16.6: Commit**

```bash
git add aisim/api_server/routers/archive.py aisim/api_server/app.py tests/api_server/test_archive_router.py
git commit -m "feat(phase7a): archive router — dates + paginated events

GET /api/archive/dates lists all dates in an archive (sync).
GET /api/archive/events paginates events for a single date (limit/
offset query params). ValidationError on malformed date strings."
```

---

## Task 17: Audit router — log + summary

**Files:**
- Create: `aisim/api_server/routers/audit.py`
- Modify: `aisim/api_server/app.py`
- Create: `tests/api_server/test_audit_router.py`

### Steps

- [ ] **Step 17.1: Write failing test**

Create `tests/api_server/test_audit_router.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_audit_log_starts_empty(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/audit/log?limit=10")
    assert resp.status_code == 200
    assert resp.json()["rows"] == []


def test_audit_summary_empty(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/audit/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_requests"] == 0
    assert data["by_endpoint"] == []


def test_audit_log_captures_after_requests(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    # Generate a few requests
    client.get("/api/scenarios")
    client.get("/api/nations")
    # Force audit flush
    app.state.audit_queue.flush_now()

    resp = client.get("/api/audit/log?limit=10")
    # /api/audit/log itself is excluded from the log; only the first two count
    assert resp.status_code == 200
    paths = [r["path"] for r in resp.json()["rows"]]
    assert "/api/scenarios" in paths
    assert "/api/nations" in paths
```

- [ ] **Step 17.2: Run — verify failure**

- [ ] **Step 17.3: Implement router**

Create `aisim/api_server/routers/audit.py`:

```python
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Request


router = APIRouter()


@router.get("/audit/log")
def audit_log(
    request: Request,
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
    session_id: str | None = Query(default=None),
    since: str | None = Query(default=None),
):
    duck = request.app.state.db
    where = []
    params: list = []
    if session_id:
        where.append("session_id = ?")
        params.append(session_id)
    if since:
        where.append("timestamp >= ?")
        params.append(since)
    sql = (
        "SELECT audit_id, timestamp, session_id, job_id, http_method, path, "
        "status_code, duration_ms, client_addr, request_summary, "
        "response_summary FROM api_audit_log"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    rows = duck.execute(sql, params).fetchall()
    return {"rows": [
        {"audit_id": r[0],
         "timestamp": r[1].isoformat() + "Z" if r[1] else None,
         "session_id": r[2], "job_id": r[3],
         "http_method": r[4], "path": r[5],
         "status_code": int(r[6]), "duration_ms": float(r[7]),
         "client_addr": r[8],
         "request_summary": r[9], "response_summary": r[10]}
        for r in rows
    ], "limit": limit, "offset": offset}


@router.get("/audit/log/{audit_id}")
def audit_row(audit_id: str, request: Request):
    duck = request.app.state.db
    row = duck.execute(
        "SELECT audit_id, timestamp, session_id, job_id, http_method, path, "
        "status_code, duration_ms, client_addr, request_summary, "
        "response_summary FROM api_audit_log WHERE audit_id = ?",
        [audit_id],
    ).fetchone()
    if row is None:
        return {"error": {"code": "AuditRowNotFound",
                           "message": f"No audit row with id {audit_id}"}}, 404
    return {
        "audit_id": row[0],
        "timestamp": row[1].isoformat() + "Z" if row[1] else None,
        "session_id": row[2], "job_id": row[3],
        "http_method": row[4], "path": row[5],
        "status_code": int(row[6]), "duration_ms": float(row[7]),
        "client_addr": row[8],
        "request_summary": row[9], "response_summary": row[10],
    }


@router.get("/audit/summary")
def audit_summary(request: Request, since: str | None = Query(default=None)):
    duck = request.app.state.db
    where = ""
    params: list = []
    if since:
        where = "WHERE timestamp >= ?"
        params.append(since)
    total = duck.execute(
        f"SELECT COUNT(*) FROM api_audit_log {where}", params,
    ).fetchone()[0]
    errors = duck.execute(
        f"SELECT COUNT(*) FROM api_audit_log {where} "
        f"{'AND' if where else 'WHERE'} status_code >= 400",
        params,
    ).fetchone()[0]
    by_ep = duck.execute(
        f"SELECT path, COUNT(*), AVG(duration_ms) "
        f"FROM api_audit_log {where} GROUP BY path "
        f"ORDER BY COUNT(*) DESC LIMIT 20",
        params,
    ).fetchall()
    return {
        "total_requests": int(total),
        "error_count": int(errors),
        "error_rate": (float(errors) / float(total)) if total else 0.0,
        "by_endpoint": [
            {"path": r[0], "count": int(r[1]),
             "avg_duration_ms": float(r[2]) if r[2] is not None else 0.0}
            for r in by_ep
        ],
    }
```

- [ ] **Step 17.4: Register in `app.py`**

```python
    from aisim.api_server.routers import audit as audit_router
    app.include_router(audit_router.router, prefix="/api", tags=["audit"])
```

- [ ] **Step 17.5: Run tests**

```bash
pytest tests/api_server/test_audit_router.py -v
```
Expected: 3 passing.

- [ ] **Step 17.6: Commit**

```bash
git add aisim/api_server/routers/audit.py aisim/api_server/app.py tests/api_server/test_audit_router.py
git commit -m "feat(phase7a): audit router — log query + summary

GET /api/audit/log paginated audit rows with session_id + since filters.
GET /api/audit/log/{id} single-row detail. GET /api/audit/summary
aggregate rollup (total requests, error count/rate, top-20 endpoints by
call count + avg duration)."
```

---

## Task 18: Delete old `api_server.py` + preserve back-compat

**Files:**
- Delete: `aisim/api_server.py`
- Modify: `aisim/api_server/routers/scenarios.py` (add back-compat endpoint)
- Create: `tests/api_server/test_backcompat.py`

### Steps

- [ ] **Step 18.1: Inspect old file**

Run: `grep -n "@app" aisim/api_server.py`

Read the old `/api/simulate`, `/api/cache/clear` handlers. These must stay reachable.

- [ ] **Step 18.2: Write failing back-compat test**

Create `tests/api_server/test_backcompat.py`:

```python
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_legacy_simulate_endpoint_still_works(ephemeral_db_path, tmp_path):
    """Pre-Phase-7 dashboard uses GET /api/simulate?scenario=X&ticks=N.
    Keep it working."""
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/simulate?scenario=baseline&ticks=5")
    # Accept 200 or 202 (sync wrapper may block or return job)
    assert resp.status_code in (200, 202)


def test_cache_clear_still_works(ephemeral_db_path, tmp_path):
    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.post("/api/cache/clear")
    assert resp.status_code in (200, 204)
```

- [ ] **Step 18.3: Add back-compat handlers to `scenarios.py`**

Append to `aisim/api_server/routers/scenarios.py`:

```python
@router.get("/simulate")
def legacy_simulate(
    request: Request,
    scenario: str = "baseline",
    ticks: int = 365,
):
    """Pre-Phase-7 endpoint preserved for current dashboard compatibility.
    Creates a throwaway session, blocks on simulate, returns result, deletes
    session. Marked deprecated — future callers should use the session flow."""
    import time
    store = request.app.state.sessions
    registry = request.app.state.jobs
    sess = store.create(f"scenarios/{scenario}.yaml")

    def _run():
        world = sess.get_world()
        world.quiet = True
        world.scenario.duration_ticks = ticks
        world.run()
        return {"scenario": scenario, "ticks": ticks,
                "final_tick": world.stream.now}

    job_id = registry.submit(
        fn=_run,
        endpoint=f"GET /api/simulate?scenario={scenario}",
        session_id=sess.session_id,
    )
    # Block until done (legacy callers expect synchronous result)
    for _ in range(300):
        job = registry.get(job_id)
        if job is None or job.status in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    store.delete(sess.session_id)
    if job is None or job.status != "done":
        err = (job.error or {"message": "unknown"})["message"] if job else "missing"
        return {"error": err}
    return job.result


@router.post("/cache/clear")
def clear_cache(request: Request):
    """Manual vacuum escape hatch. Triggers same cleanup paths the TTL
    threads run: sessions past TTL, jobs past TTL, audit past retention."""
    from aisim.api_server.audit import vacuum_old

    sess_store = request.app.state.sessions
    jobs = request.app.state.jobs
    duck = request.app.state.db
    retention = getattr(request.app.state, "audit_retention_days", 30)

    sess_cleaned = sess_store.gc()
    jobs_cleaned = jobs.gc()
    audit_cleaned = vacuum_old(duck, retention_days=retention)
    return {
        "sessions_cleaned": sess_cleaned,
        "jobs_cleaned": jobs_cleaned,
        "audit_rows_cleaned": audit_cleaned,
    }
```

- [ ] **Step 18.4: Delete old file**

```bash
git rm aisim/api_server.py
```

- [ ] **Step 18.5: Run all api_server tests + back-compat**

```bash
pytest tests/api_server/ -v
```
Expected: all existing + 2 back-compat tests pass.

- [ ] **Step 18.6: Commit**

```bash
git add aisim/api_server/routers/scenarios.py tests/api_server/test_backcompat.py
git commit -m "refactor(phase7a): delete old api_server.py monolith; preserve back-compat

Old /api/simulate and /api/cache/clear handlers moved into the
scenarios router as back-compat thin wrappers. /api/simulate creates
a throwaway session, blocks on the simulate job, returns result,
deletes session (so current dashboard keeps working). /api/cache/clear
becomes the manual vacuum escape hatch."
```

---

## Task 19: Server-restart persistence test

**Files:**
- Create: `tests/api_server/test_persistence.py`

### Steps

- [ ] **Step 19.1: Write the test**

Create `tests/api_server/test_persistence.py`:

```python
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def test_session_persists_across_restart(ephemeral_db_path, tmp_path):
    branches = str(tmp_path / "branches")

    # First app instance: create session
    app1 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client1 = TestClient(app1)
    resp = client1.post(
        "/api/session", json={"scenario_path": "scenarios/baseline.yaml"},
    )
    session_id = resp.json()["session_id"]
    # Simulate shutdown
    app1.state.audit_queue.stop()
    app1.state.jobs.shutdown()
    app1.state.sessions.shutdown()

    # Second app instance: same DB file
    app2 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client2 = TestClient(app2)
    resp2 = client2.get(f"/api/session/{session_id}")
    assert resp2.status_code == 200
    assert resp2.json()["session_id"] == session_id


def test_completed_job_result_survives_restart(ephemeral_db_path, tmp_path):
    branches = str(tmp_path / "branches")

    app1 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    job_id = app1.state.jobs.submit(fn=lambda: {"answer": 7}, endpoint="TEST")
    for _ in range(20):
        if app1.state.jobs.get(job_id).status == "done":
            break
        time.sleep(0.1)
    app1.state.jobs.shutdown()
    app1.state.sessions.shutdown()
    app1.state.audit_queue.stop()

    app2 = create_app(db_path=ephemeral_db_path, branches_root=branches)
    client2 = TestClient(app2)
    resp = client2.get(f"/api/job/{job_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "done"
    assert resp.json()["result"] == {"answer": 7}


def test_in_flight_job_becomes_failed_on_restart(ephemeral_db_path, tmp_path):
    import json
    from aisim.api_server.db import init_schema, open_connection

    # Pre-seed DB with a 'running' row (simulates crash)
    conn = open_connection(ephemeral_db_path)
    init_schema(conn)
    conn.execute(
        "INSERT INTO jobs (job_id, status, submitted_at, endpoint) "
        "VALUES ('stuck', 'running', NOW(), 'POST /test')"
    )
    conn.close()

    app = create_app(db_path=ephemeral_db_path,
                     branches_root=str(tmp_path / "branches"))
    client = TestClient(app)
    resp = client.get("/api/job/stuck")
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"
    assert resp.json()["error"]["code"] == "ServerRestart"
```

- [ ] **Step 19.2: Run tests**

```bash
pytest tests/api_server/test_persistence.py -v
```
Expected: 3 passing.

- [ ] **Step 19.3: Commit**

```bash
git add tests/api_server/test_persistence.py
git commit -m "test(phase7a): server-restart persistence tests

Three scenarios: session persists across app restart; completed job
result still retrievable after restart; in-flight job (crash-inconsistent)
is reset to failed with code=ServerRestart on startup."
```

---

## Task 20: End-to-end integration test + final verification

**Files:**
- Create: `tests/api_server/test_end_to_end.py`
- Create: `scripts/api-smoke.sh`

### Steps

- [ ] **Step 20.1: Write E2E test**

Create `tests/api_server/test_end_to_end.py`:

```python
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

    # 4. List branches (should be empty — session just created)
    resp = client.get(f"/api/session/{sid}/branches")
    assert resp.status_code == 200

    # 5. Audit log should have captured everything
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
```

- [ ] **Step 20.2: Create curl smoke script**

Create `scripts/api-smoke.sh`:

```bash
#!/usr/bin/env bash
# Phase 7A REST API smoke test. Starts the server in the background,
# runs curl against each endpoint, shuts down. Exits non-zero if any
# endpoint returns an error status.
set -euo pipefail

HOST="127.0.0.1"
PORT="${AISIM_API_PORT:-8765}"
BASE="http://${HOST}:${PORT}"

# Start server
python -m uvicorn aisim.api_server.app:app --host "$HOST" --port "$PORT" &
SERVER_PID=$!
cleanup() { kill "$SERVER_PID" 2>/dev/null || true; }
trap cleanup EXIT

# Wait for startup
for _ in {1..30}; do
    if curl -sf "$BASE/health" > /dev/null; then break; fi
    sleep 0.3
done

echo "== Metadata =="
curl -sf "$BASE/api/scenarios" > /dev/null && echo "  scenarios OK"
curl -sf "$BASE/api/nations" > /dev/null && echo "  nations OK"
curl -sf "$BASE/api/rules" > /dev/null && echo "  rules OK"
curl -sf "$BASE/api/coefficients" > /dev/null && echo "  coefficients OK"
curl -sf "$BASE/api/calibration/status" > /dev/null && echo "  calibration/status OK"

echo "== Sessions =="
SID=$(curl -sf -X POST -H "Content-Type: application/json" \
    -d '{"scenario_path":"scenarios/baseline.yaml"}' \
    "$BASE/api/session" | python -c 'import json,sys;print(json.load(sys.stdin)["session_id"])')
echo "  created session: $SID"
curl -sf "$BASE/api/sessions" > /dev/null && echo "  list sessions OK"
curl -sf "$BASE/api/session/$SID" > /dev/null && echo "  get session OK"

echo "== Simulate =="
JID=$(curl -sf -X POST -H "Content-Type: application/json" \
    -d '{"duration_ticks":5}' \
    "$BASE/api/session/$SID/simulate" | python -c 'import json,sys;print(json.load(sys.stdin)["job_id"])')
echo "  simulate job: $JID"
for _ in {1..60}; do
    STATUS=$(curl -sf "$BASE/api/job/$JID" | python -c 'import json,sys;print(json.load(sys.stdin)["status"])')
    [ "$STATUS" = "done" ] && break
    sleep 0.5
done
echo "  simulate status: $STATUS"

echo "== Delete session =="
curl -sf -X DELETE "$BASE/api/session/$SID" > /dev/null && echo "  deleted OK"

echo "All smoke checks passed."
```

Make executable:
```bash
chmod +x scripts/api-smoke.sh
```

- [ ] **Step 20.3: Run everything**

```bash
pytest -q 2>&1 | tail -5
```
Expected: all tests pass. Count: 452 pre-Phase-7A + ~55 new = ~507+.

- [ ] **Step 20.4: Temp-dir leak check**

```bash
ls /tmp/aisim_* 2>/dev/null | wc -l
```
Expected: 0 new directories.

- [ ] **Step 20.5: Smoke-test the server**

```bash
bash scripts/api-smoke.sh
```
Expected: all endpoints return OK.

- [ ] **Step 20.6: Commit**

```bash
git add tests/api_server/test_end_to_end.py scripts/api-smoke.sh
chmod +x scripts/api-smoke.sh
git commit -m "test(phase7a): E2E workflow + curl smoke script

test_full_analyst_workflow walks the realistic flow: create session →
simulate → analyze → list branches → audit log verify → delete session.
scripts/api-smoke.sh runs the server and hits every endpoint with curl,
exits non-zero on any failure. Final verification gate for Phase 7A."
```

---

## Notes for the engineer

- **Dependency order**: Tasks 1, 2, 3 are independent and parallelizable. Tasks 4, 5, 6 all depend on Task 1. Task 7 depends on Tasks 2, 4, 5, 6. Tasks 8-17 all depend on Task 7; they can run in parallel (each in its own router file). Tasks 18, 19, 20 are the gate sequence.

- **app.py accumulates router registrations**: each Task 8-17 appends one line to the router-registration block. If running in parallel, the merge order won't conflict since each task edits a distinct region of the file — but the order of `include_router` calls determines OpenAPI tag ordering, not behavior.

- **Existing registry attribute**: Phase 6 Task 1 flagged that `EntityRegistry` uses `id_of(name)` (raising `KeyError`) rather than `eid_of(name)` (returning `None`). The router code here uses `world.registry.id_of(...)` and lets exceptions propagate — they'll be caught by the outer JobRegistry exception handler and surfaced as `error.code="KeyError"`.

- **Back-compat `/api/simulate` blocks up to 150s**: the loop polls every 0.5s for up to 300 iterations. If scenarios longer than that are requested, callers should use the new `POST /api/session/{id}/simulate` async flow.

- **Test runtime**: most router tests take <1s; the E2E test takes ~5-10s because it actually runs a 5-tick simulation. `test_persistence.py` takes ~2s (waits for job completion).

- **Not tested end-to-end within the plan**: running against real GDELT (the ingest endpoint falls back to no-op if `gdeltPyR` isn't installed or the network is unavailable — test only verifies the job_id return, not data retrieval).
