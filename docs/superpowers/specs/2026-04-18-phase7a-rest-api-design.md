# Phase 7A — REST API Layer

**Status:** Design approved; ready for implementation plan
**Date:** 2026-04-18
**Depends on:** Phases 1-6 (all merged to `main`)
**Parent spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` § 9

## 1. Goal

Expose all AISim engine capabilities (Phases 1-6) as a session-scoped,
persistent, fully-async REST API that:

- Maps 1:1 onto the existing Python API (`aisim.api`, `aisim.evolution.*`,
  `aisim.engine.branch_manager.*`).
- Supports multi-session analyst workflows (multiple concurrent scenarios +
  branches) without re-running simulations from scratch on every request.
- Returns `job_id` for any operation that may take more than ~100ms, with
  polling via `GET /api/job/{id}`.
- Persists sessions, jobs, and audit logs to DuckDB so analysts can resume
  after server restart and inspect historical activity.
- Provides the REST contract that Phase 7B (dashboard) will consume.

Phase 7B (React dashboard) is intentionally deferred to a follow-up cycle
and is out of scope here.

## 2. Design Decisions

Four load-bearing decisions were resolved during brainstorming:

### 2.1 Scope — REST API only (Phase 7B deferred)

The original spec bundled API + dashboard. Phase 7A ships only the API
contract — dashboard work gets its own brainstorm + spec + plan because
it needs design polish, not just endpoint plumbing.

### 2.2 State model — session registry

Every multi-step workflow (analyze event in a scenario, fork, compare
branches) operates on an explicit `session_id`. Session holds `{World,
BranchManager, Archive, last_touched_at}`. Sessions expire after 30 min
of inactivity. Alternatives considered:

- *Stateless per-request*: rejected — every endpoint would re-run the
  scenario from scratch; catastrophically slow.
- *Global singleton world*: rejected — can't support concurrent branches
  or side-by-side scenarios (Phase 5's raison d'être).

### 2.3 Execution model — fully async via in-memory job registry + persisted results

Any endpoint that could exceed ~100ms returns `{"job_id": ...}` and the
client polls `GET /api/job/{id}`. Trivially-fast read endpoints (session
CRUD, metadata, calibration status) stay sync. Implementation uses
`concurrent.futures.ThreadPoolExecutor` (max_workers=4) to avoid
re-architecting the synchronous Python API into asyncio.

### 2.4 Persistence — DuckDB with sessions + jobs + audit log

Three tables in `data/api_state.db`:

- `sessions` — survives server restart; `World` is lazily re-materialized
  on first post-restart access.
- `jobs` — completed job results stored for 1 hour so analysts can
  retrieve results after long operations without holding connections.
- `api_audit_log` — every non-audit HTTP request captured (method, path,
  status, duration, summaries of request/response bodies). 30-day
  rolling retention, queryable via `/api/audit/log`.

DuckDB chosen because:
1. Already a dependency (rules engine + Phase 6 match_counters).
2. Single-file, single-process-safe.
3. Good at analytical queries for `/api/audit/summary` rollups.
4. No new package, no schema-migration framework needed (single
   `CREATE TABLE IF NOT EXISTS ...` at startup is sufficient for MVP).

## 3. Architecture

```
Analyst (curl / requests / future dashboard)
   │
   │ 1. POST /api/session              → {session_id: "abc"}
   │    {scenario_path: "baseline.yaml"}
   │
   │ 2. POST /api/session/abc/analyze  → {job_id: "job1"}
   │    {event_type, source, target, tick, payload}
   │
   │ 3. GET /api/job/job1 (poll ~1s)   → {status: "done", result: {...}}
   │
   ▼
FastAPI app (aisim/api_server/app.py)
   │
   │   Audit middleware captures every request → api_audit_log queue
   │
   ├── SessionStore (aisim/api_server/sessions.py)
   │     sessions:       {session_id: Session{World, BranchManager, ...}}
   │     TTL:            30 min inactivity
   │     Persistence:    sessions table in DuckDB
   │
   ├── JobRegistry (aisim/api_server/jobs.py)
   │     jobs:            {job_id: Job{status, result, error, progress}}
   │     Executor:        ThreadPoolExecutor(max_workers=4)
   │     TTL:             1 hour post-completion
   │     Persistence:     jobs table in DuckDB
   │
   └── Routers (aisim/api_server/routers/*.py)
         metadata:        sync, fast
         sessions:        sync CRUD
         jobs:            sync polling
         scenarios:       POST simulate/analyze (async)
         causal:          event/entity/edge history (async)
         temporal:        timeline (async)
         branches:        CRUD + compare (async)
         evolution:       match/recalibrate/ingest (async) + status (sync)
         archive:         dates/events (sync, paginated)
         audit:           log query (sync)

All handlers delegate to the existing Python API — no engine changes.
```

## 4. Endpoint Catalog (31 endpoints)

### 4.1 Metadata (sync, fast)
- `GET /api/scenarios`
- `GET /api/nations`
- `GET /api/rules`
- `GET /api/coefficients`
- `GET /api/calibration/status`

### 4.2 Sessions (sync CRUD)
- `POST /api/session` — create from scenario_path
- `GET /api/sessions` — list active
- `GET /api/session/{id}` — single session detail
- `DELETE /api/session/{id}` — tear down

### 4.3 Jobs (sync polling)
- `GET /api/job/{id}` — status + result
- `DELETE /api/job/{id}` — cancel (if pending/running)

### 4.4 Scenario operations (async)
- `POST /api/session/{id}/simulate` — run to completion
- `POST /api/session/{id}/analyze` — inject event + ConsequenceMap

### 4.5 Causal queries (async)
- `GET /api/session/{id}/event/{event_id}/consequences`
- `GET /api/session/{id}/event/{event_id}/accuracy`
- `GET /api/session/{id}/entity/{name}/causal-history`
- `GET /api/session/{id}/edge/{src}/{tgt}/{type}/history`

### 4.6 Temporal (async)
- `GET /api/session/{id}/timeline/{tick}` (`?components=...&edges=...` filters)

### 4.7 Branches (async)
- `POST /api/session/{id}/branch` — fork
- `GET /api/session/{id}/branches` — list
- `GET /api/session/{id}/branch/compare?a=...&b=...&tick=...` — BranchDiff

### 4.8 Phase 6 (async)
- `POST /api/session/{id}/match-predictions`
- `POST /api/session/{id}/recalibrate`
- `POST /api/ingest` — GDELT fetch

### 4.9 Archive (sync, paginated)
- `GET /api/archive/dates?archive_path=...`
- `GET /api/archive/events?archive_path=...&date=...&limit=100&offset=0`

### 4.10 Audit (sync)
- `GET /api/audit/log?limit=100&offset=0&session_id=...&since=ISO`
- `GET /api/audit/log/{audit_id}`
- `GET /api/audit/summary?since=ISO`

### 4.11 Back-compat (unchanged shape, new plumbing)
- `GET /api/simulate?scenario=X&ticks=N` — pre-existing endpoint that
  today's dashboard uses. Kept as a thin wrapper that creates a
  single-use session, blocks on the simulate job until done, returns
  result, tears down the session. Marked deprecated in docstring.
- `POST /api/cache/clear` — existing cache-clearing endpoint. In the
  new architecture, its role is expired-resource cleanup: triggers the
  same vacuum path the background TTL thread runs (drop expired sessions,
  expired jobs, aged audit rows). Kept as a manual cleanup escape hatch.

## 5. Schemas

### 5.1 Common response envelope

Success responses carry the raw result. Error responses use:

```json
{"error": {"code": "SessionNotFound" | "ValidationError" | "JobCancelled"
                  | "TickOutOfRange" | "ScenarioNotFound" | "ArchiveEmpty"
                  | "Overloaded" | "ServerRestart" | ...,
            "message": "human-readable",
            "details": {"session_id": "abc123", ...}}}
```

HTTP status codes: `400` (validation), `404` (not found), `409`
(conflict, e.g. duplicate branch name), `429` (rate limit — future),
`500` (unhandled), `503` (thread pool overload).

### 5.2 Session object

```json
{"session_id": "abc123",
 "scenario": "baseline",
 "scenario_path": "scenarios/baseline.yaml",
 "created_at": "2026-04-18T12:00:00Z",
 "last_touched_at": "2026-04-18T12:07:00Z",
 "expires_at": "2026-04-18T12:37:00Z",
 "branch_count": 2,
 "world_rehydrated": true}
```

### 5.3 Job object

```json
{"job_id": "job789",
 "session_id": "abc123",                   // nullable (e.g. /api/ingest)
 "status": "pending"|"running"|"done"|"failed"|"cancelled",
 "endpoint": "POST /api/session/abc123/simulate",
 "submitted_at": "...", "started_at": "...", "completed_at": "...",
 "progress": 0.42,                         // nullable
 "result": { /* endpoint-specific */ },    // present when done
 "error": { "code": "...", "message": "..." }}
```

### 5.4 ConsequenceMap (from /api/analyze)

```json
{"event_id": 4521,
 "consequence_map": {
    "immediate": [{"entity": "china", "entity_eid": 1,
                    "component": "Economy", "field": "gdp",
                    "delta": -1.2e10, "confidence": 0.82,
                    "horizon": "medium", "hop_depth": 1,
                    "path_signature": "SANCTIONS"}],
    "secondary": [...],
    "tertiary": [...]
 },
 "path_count": 87}
```

### 5.5 Timeline (from /api/timeline/{tick})

```json
{"tick": 100.0,
 "entities": {
    "usa": {"Economy.gdp": 22e12, "Military.strength": 0.85, ...},
    "china": {...}
 },
 "edges": {
    "TRADES_WITH": [{"src": "usa", "tgt": "china",
                      "src_eid": 0, "tgt_eid": 1,
                      "volume": 7.5e9, "weight": 0.5}],
    "RIVALS": [...]
 }}
```

Query params filter payload: `?components=Economy,Military`, `?edges=TRADES_WITH,RIVALS`.

### 5.6 BranchDiff

Direct JSON serialization of `aisim.engine.branch_diff.BranchDiff`:

```json
{"divergence_tick": 100.0,
 "compared_at_tick": 150.0,
 "entity_diffs": [{"eid": 0, "component": "Economy", "field": "gdp",
                    "value_a": 22e12, "value_b": 20e12, "delta": -2e12}],
 "edge_diffs": [{"edge_type": "TRADES_WITH",
                  "source_eid": 0, "target_eid": 1,
                  "field": "volume", "value_a": 7.5e9, "value_b": 1.5e9}],
 "event_count_a": 0, "event_count_b": 0}
```

### 5.7 MatchReport

```json
{"confirmed": 45, "missed": 12, "surprise": 8, "pending": 103,
 "accuracy": 0.79,
 "confirmed_examples": [{"prediction_id": ..., "observation_event_id": ...,
                          "score": 0.85, "horizon_days_used": 30}],
 "surprise_examples": [...]}
```

### 5.8 CalibrationReport

Direct JSON serialization of `aisim.evolution.slow_calibrator.CalibrationReport`,
with archive_window tuples converted to `[from_date, to_date]` arrays.

## 6. Persistence (DuckDB schema)

```sql
CREATE TABLE IF NOT EXISTS sessions (
    session_id VARCHAR PRIMARY KEY,
    scenario_path VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL,
    last_touched_at TIMESTAMP NOT NULL,
    ttl_seconds INT DEFAULT 1800,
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
    ttl_seconds INT DEFAULT 3600
);

CREATE TABLE IF NOT EXISTS api_audit_log (
    audit_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    session_id VARCHAR,
    job_id VARCHAR,
    http_method VARCHAR NOT NULL,
    path VARCHAR NOT NULL,
    status_code INT NOT NULL,
    duration_ms DOUBLE NOT NULL,
    client_addr VARCHAR,
    request_summary VARCHAR,
    response_summary VARCHAR
);

CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON api_audit_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_session   ON api_audit_log(session_id);
CREATE INDEX IF NOT EXISTS idx_jobs_session    ON jobs(session_id);
```

## 7. Lifecycle

### 7.1 Server startup

1. Open DuckDB connection at `data/api_state.db`; create tables if absent.
2. Drop rows past TTL (sessions >30min idle, jobs >1h done, audit >30 days).
3. Reset in-flight jobs (`status='running'` or `'pending'`) to `status='failed'`,
   error.code=`ServerRestart`. Reason: worker threads are gone; result would
   never arrive.
4. Surviving sessions keep their rows; `World`/`BranchManager` objects are
   NOT restored — they lazy-rehydrate on next request.

### 7.2 Session lifecycle

- **Create**: `POST /api/session` reads scenario, builds `World`,
  allocates per-session `BranchManager` root, writes row.
- **Touch**: every request updates `last_touched_at`.
- **Expire**: background thread scans every 5 min; sessions with
  `now - last_touched_at > ttl_seconds` get cleaned up
  (`World.cleanup()` + `shutil.rmtree(kuzu_dir)`) and row deleted.
- **Delete**: explicit `DELETE /api/session/{id}` same path as expire.
- **Rehydrate**: after server restart, first request to a session triggers
  `World.from_scenario(scenario_path)`; cached for remainder of TTL.

### 7.3 Job lifecycle

- **Submit**: handler calls `JobRegistry.submit(fn, *args)`. Returns `job_id`.
  Row written with `status='pending'`.
- **Execute**: `ThreadPoolExecutor` pulls from queue; updates
  `status='running'`, `started_at=NOW()`. Runs the Python API function.
- **Complete**: on success, serializes result to JSON, stores in `jobs.result_json`,
  `status='done'`. On exception, serializes `{code, message, details}` to
  `jobs.error_json`, `status='failed'`.
- **Cancel**: `DELETE /api/job/{id}` sets `status='cancelled'`; if already
  running, the cancel is best-effort (thread executor doesn't truly
  preempt); if done, 409 Conflict.
- **TTL**: cleanup thread drops rows past `completed_at + ttl_seconds`.

### 7.4 Audit log

- Middleware registered via `app.add_middleware(AuditMiddleware)`.
- Captures on request enter: method, path, session_id (parsed from URL),
  client addr, truncated request body (≤2KB).
- On response: status, duration, truncated response body (≤2KB).
- Writes to in-memory queue; background flusher inserts into DuckDB
  every 2s (batch insert for performance).
- Paths excluded: `/docs`, `/openapi.json`, `/api/audit/*`, `/health`.
- Retention: background vacuum thread drops rows older than
  `AISIM_AUDIT_RETENTION_DAYS` (default 30).

## 8. File Inventory

### 8.1 New files

| File | Purpose | LOC |
|---|---|---|
| `aisim/api_server/__init__.py` | Re-export `app` (backcompat import path) | 10 |
| `aisim/api_server/app.py` | FastAPI construction, CORS, router registration, middleware | ~90 |
| `aisim/api_server/db.py` | DuckDB connection mgmt + schema bootstrap | ~120 |
| `aisim/api_server/sessions.py` | `SessionStore` + TTL thread + lazy-rehydrate | ~180 |
| `aisim/api_server/jobs.py` | `JobRegistry` + `ThreadPoolExecutor` + persistence | ~200 |
| `aisim/api_server/audit.py` | `AuditMiddleware` + queue + flusher + vacuum | ~150 |
| `aisim/api_server/errors.py` | Error schema + exception handlers | ~60 |
| `aisim/api_server/schemas.py` | Pydantic request/response models | ~280 |
| `aisim/api_server/routers/metadata.py` | Scenarios/nations/rules/coefficients/calibration status | ~100 |
| `aisim/api_server/routers/sessions.py` | Session CRUD | ~100 |
| `aisim/api_server/routers/jobs.py` | Job polling + cancel | ~70 |
| `aisim/api_server/routers/scenarios.py` | Simulate, analyze | ~130 |
| `aisim/api_server/routers/causal.py` | Event/entity/edge history | ~160 |
| `aisim/api_server/routers/temporal.py` | Timeline | ~90 |
| `aisim/api_server/routers/branches.py` | Branch CRUD + compare | ~130 |
| `aisim/api_server/routers/evolution.py` | Match/recalibrate/ingest | ~150 |
| `aisim/api_server/routers/archive.py` | Archive dates + events | ~90 |
| `aisim/api_server/routers/audit.py` | Log + summary | ~80 |
| `tests/api_server/__init__.py` | Package init | 0 |
| `tests/api_server/conftest.py` | Shared fixtures: TestClient, ephemeral DB, session factory | ~80 |
| `tests/api_server/test_sessions.py` | Session CRUD + TTL expiry | ~140 |
| `tests/api_server/test_jobs.py` | Job lifecycle + cancellation | ~140 |
| `tests/api_server/test_persistence.py` | Server-restart scenarios | ~140 |
| `tests/api_server/test_audit.py` | Middleware + queue + query + retention | ~130 |
| `tests/api_server/test_scenarios.py` | Simulate + analyze | ~160 |
| `tests/api_server/test_causal.py` | Event/entity/edge history + pagination | ~200 |
| `tests/api_server/test_temporal.py` | Timeline endpoint + filters | ~120 |
| `tests/api_server/test_branches.py` | Branch CRUD + compare | ~200 |
| `tests/api_server/test_evolution.py` | Match, recalibrate, ingest | ~220 |
| `tests/api_server/test_archive.py` | Archive browsing + pagination | ~100 |
| `tests/api_server/test_end_to_end.py` | Full analyst workflow | ~180 |

**Total estimated**: ~3,000 LOC (~1,700 impl + ~1,300 tests).

### 8.2 Modified files

| File | Change |
|---|---|
| `aisim/api_server.py` | DELETED — contents split into `aisim/api_server/*`. Back-compat `GET /api/simulate` lives in `routers/scenarios.py` |
| `aisim/api.py` | No changes. The REST layer wraps this module; this module doesn't know about HTTP |

### 8.3 Directory structure

```
aisim/
  api_server/
    __init__.py
    app.py
    db.py
    sessions.py
    jobs.py
    audit.py
    errors.py
    schemas.py
    routers/
      __init__.py
      metadata.py
      sessions.py
      jobs.py
      scenarios.py
      causal.py
      temporal.py
      branches.py
      evolution.py
      archive.py
      audit.py

data/
  api_state.db      # new: DuckDB persistence file

tests/api_server/
  __init__.py
  conftest.py
  test_*.py         # 11 test modules
```

## 9. Testing Strategy

### 9.1 Unit tests (fast)

Every router has its own test file using FastAPI's `TestClient`.
Fixtures:
- `client` — `TestClient(app)` with ephemeral DuckDB file in `tempfile.TemporaryDirectory`.
- `session_id` — factory that creates a session on `scenarios/baseline.yaml`.
- `archive_dir` — factory that creates a tempdir archive seeded with N synthetic events.

Pattern per endpoint: happy path + validation error + 404 + 409 (if applicable).

### 9.2 Persistence tests

`test_persistence.py` exercises the restart path:
- Open server, create session + submit job, write DB file.
- Simulate restart by constructing a new app pointing at the same DB file.
- Verify session is queryable, in-flight jobs are `failed` with
  `code=ServerRestart`, completed job results still retrievable.

### 9.3 Audit tests

- Middleware fires on every non-excluded endpoint → audit row present.
- Flusher batches writes correctly (no data loss under rapid requests).
- `GET /api/audit/log` pagination + filtering works.
- Retention vacuum drops rows older than N days.

### 9.4 End-to-end

`test_end_to_end.py` — a single test that walks the realistic analyst
workflow: create session → simulate → analyze → branch → compare →
match-predictions → recalibrate (n_calls=3) → verify audit log has all
the expected rows → delete session → confirm cleanup.

### 9.5 Regression

- 452 existing tests continue to pass.
- Old `GET /api/simulate?scenario=X&ticks=N` works byte-identical to
  today (contract test). Existing dashboard at `dashboard/` must
  continue to function without changes.

## 10. Configuration

All tunables via environment variables with sensible defaults:

```
AISIM_API_HOST                default 127.0.0.1
AISIM_API_PORT                default 8000
AISIM_CORS_ORIGINS            default "http://localhost:5173,http://localhost:3000"
AISIM_DB_PATH                 default "data/api_state.db"
AISIM_MAX_WORKERS             default 4
AISIM_MAX_SESSIONS            default 8
AISIM_SESSION_TTL_SECONDS     default 1800
AISIM_JOB_TTL_SECONDS         default 3600
AISIM_AUDIT_RETENTION_DAYS    default 30
AISIM_AUDIT_FLUSH_INTERVAL_SEC default 2
```

## 11. Exit Criteria

1. All new unit + integration tests pass.
2. Full suite green (expect ~500+ tests; 452 pre-Phase-7 + ~55 new).
3. Zero temp-dir leaks under full suite.
4. Back-compat `GET /api/simulate` returns byte-identical output to
   pre-Phase-7 invocation on `scenarios/baseline.yaml`.
5. Server-restart persistence test passes: create session, submit job,
   restart, re-query — session still reachable, job result still
   retrievable.
6. Audit log captures 100% of non-audit endpoint requests during E2E run.
7. `curl` smoke tests for all 31 endpoints succeed — documented in
   `scripts/api-smoke.sh`.
8. Auto-generated OpenAPI docs at `/docs` cover every endpoint with
   request + response schema + example.

## 12. Out of Scope

- Phase 7B dashboard (separate cycle).
- WebSocket / SSE streaming.
- Authentication / authorization.
- Multi-process or multi-replica deployment.
- Request rate limiting (per-client or global).
- Schema migrations (single-version schema; future versions need their
  own migration strategy).
- Async Python (`async def`) refactor of the engine — the API uses
  thread-pool workers to wrap the synchronous engine without rewriting it.
- Long-term audit log archival to cold storage.

## 13. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Thread pool exhaustion (4 workers; simulate × 5 kicks off simultaneously) | Submission returns 503 `Overloaded` with Retry-After; client backs off. |
| DuckDB write contention — audit writes + session updates + job updates could bottleneck | Audit writes batched (2s flush); session/job writes are per-request (low rate). Single-process single-DB — DuckDB handles this fine. |
| Session lazy-rehydrate takes 10+ seconds for a large scenario | First request after restart returns a job_id and rehydrates in the background. Subsequent requests use cached World. |
| Abandoned sessions accumulate on disk (Kuzu dirs not cleaned) | TTL thread + startup vacuum; monitored via `/api/audit/summary` which includes "active sessions" count. |
| In-flight jobs lost on crash | Documented — jobs marked `failed` with `code=ServerRestart` at startup. Client checks status and resubmits. |
| Request/response body truncation in audit log loses key info | 2KB default is configurable via `AISIM_AUDIT_BODY_MAX_BYTES`. Full body retrievable via `result_json` on the `jobs` table (not truncated). |
| Back-compat `GET /api/simulate` regresses | Contract test with byte-exact output; exists as a pre-Phase-7 integration test. |

## 14. Rollout

One feature branch `feat/rest-api`. Merge to `main` when exit criteria pass.
No feature flag — the new API replaces the old monolithic `api_server.py`
module. Back-compat endpoint preserves existing dashboard behavior until
Phase 7B ships a new dashboard.
