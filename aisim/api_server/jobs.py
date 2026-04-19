from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal

import duckdb

from aisim.api_server.db import db_execute, db_execute_one


JobStatus = Literal["pending", "running", "done", "failed", "cancelled", "cancelling"]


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
        # In-memory map of job_id -> Future for cancellation support.
        # Only contains futures for jobs that have not yet reached a terminal state.
        self._futures: dict[str, Future] = {}
        # In-memory map of job_id -> cancel_requested flag for cooperative cancellation.
        self._cancel_flags: dict[str, bool] = {}
        self._reset_in_flight_on_startup()

    # ------------------------------------------------------------------
    # Thread-safe DB helpers — each call opens a fresh cursor so that
    # concurrent threads never share active query state on the shared
    # connection handle (DuckDB's Python client is not thread-safe on a
    # single shared connection).
    # ------------------------------------------------------------------

    def _execute(self, sql: str, params: list | None = None) -> list:
        """Execute *sql* and return fetchall(). Always uses a fresh cursor."""
        return db_execute(self._conn, sql, params)

    def _execute_one(self, sql: str, params: list | None = None):
        """Execute *sql* and return fetchone() (a single row or None)."""
        return db_execute_one(self._conn, sql, params)

    def _reset_in_flight_on_startup(self) -> None:
        """§7.1 — any row left in 'pending'/'running' is crash-inconsistent."""
        restart_err = json.dumps({
            "code": "ServerRestart",
            "message": "Job was in flight when the server restarted",
            "details": {},
        })
        self._execute(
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
            self._execute(
                "INSERT INTO jobs (job_id, session_id, status, submitted_at, "
                "endpoint, request_json) "
                "VALUES (?, ?, 'pending', ?, ?, ?)",
                [job_id, session_id, now, endpoint,
                 _json_or_none(request_body)],
            )
            self._cancel_flags[job_id] = False
            future = self._executor.submit(self._run_job, job_id, fn, args, kwargs)
            self._futures[job_id] = future
        return job_id

    def _run_job(self, job_id: str, fn: Callable, args: tuple, kwargs: dict) -> None:
        # Check if cancelled before even starting (future.cancel() may have raced)
        with self._lock:
            if self._cancel_flags.get(job_id):
                self._futures.pop(job_id, None)
                self._cancel_flags.pop(job_id, None)
                return
            started = datetime.utcnow()
            self._execute(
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
                self._execute(
                    "UPDATE jobs SET status = 'failed', error_json = ?, "
                    "completed_at = ? WHERE job_id = ?",
                    [json.dumps(error), completed, job_id],
                )
                # Cleanup is always performed here regardless of outcome —
                # this prevents a memory leak if fn() raises unexpectedly.
                self._futures.pop(job_id, None)
                self._cancel_flags.pop(job_id, None)
            return

        completed = datetime.utcnow()
        with self._lock:
            # If cancel was requested while running, honour it now
            if self._cancel_flags.get(job_id):
                self._execute(
                    "UPDATE jobs SET status = 'cancelled', completed_at = ? "
                    "WHERE job_id = ?",
                    [completed, job_id],
                )
            else:
                self._execute(
                    "UPDATE jobs SET status = 'done', result_json = ?, "
                    "completed_at = ? WHERE job_id = ?",
                    [_json_or_none(result), completed, job_id],
                )
            # Cleanup is always performed here regardless of outcome —
            # this prevents a memory leak if fn() raises unexpectedly.
            self._futures.pop(job_id, None)
            self._cancel_flags.pop(job_id, None)

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            row = self._execute_one(
                "SELECT job_id, session_id, status, endpoint, submitted_at, "
                "started_at, completed_at, progress, result_json, error_json "
                "FROM jobs WHERE job_id = ?",
                [job_id],
            )
        if row is None:
            return None
        return Job(
            job_id=row[0],
            session_id=row[1],
            status=row[2],
            endpoint=row[3],
            submitted_at=row[4],
            started_at=row[5],
            completed_at=row[6],
            progress=row[7],
            result=_json_parse(row[8]),
            error=_json_parse(row[9]),
        )

    def cancel(self, job_id: str) -> str:
        """Cancel a job. Returns the post-cancel status string.

        Possible return values:
        - 'cancelled'   — job was pending and future was preempted, or was already cancelled
        - 'cancelling'  — job was already running; cooperative flag set, _run_job will finalise
        - 'done'/'failed' — job reached a terminal state before cancel could act

        Raises KeyError if the job does not exist.

        For queued (pending) jobs, future.cancel() prevents the job from starting
        and status becomes 'cancelled'.  For running jobs, future.cancel() returns
        False; the cooperative cancel flag is set and status becomes 'cancelling'.
        The _run_job wrapper checks this flag after fn() returns.
        """
        with self._lock:
            row = self._execute_one(
                "SELECT status FROM jobs WHERE job_id = ?", [job_id]
            )
            if row is None:
                raise KeyError(job_id)
            status = row[0]
            if status in ("done", "failed", "cancelled"):
                return status

            future = self._futures.get(job_id)
            cancelled_future = future.cancel() if future is not None else True
            now = datetime.utcnow()
            if cancelled_future:
                # Either future hadn't started yet, or there was no future tracked.
                self._cancel_flags[job_id] = True
                self._execute(
                    "UPDATE jobs SET status = 'cancelled', completed_at = ? "
                    "WHERE job_id = ?",
                    [now, job_id],
                )
                self._futures.pop(job_id, None)
                self._cancel_flags.pop(job_id, None)
                return "cancelled"
            else:
                # Job is already running — set cooperative flag; _run_job checks it
                self._cancel_flags[job_id] = True
                self._execute(
                    "UPDATE jobs SET status = 'cancelling' WHERE job_id = ?",
                    [job_id],
                )
                return "cancelling"

    def gc(self) -> int:
        with self._lock:
            self._execute(
                "DELETE FROM jobs "
                "WHERE completed_at IS NOT NULL "
                "AND completed_at < NOW() - INTERVAL (ttl_seconds) SECOND"
            )
        return 0

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
