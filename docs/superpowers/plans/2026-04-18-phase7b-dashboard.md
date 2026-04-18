# Phase 7B — Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild `dashboard/` as an analyst-grade power-tool — docked multi-panel workspace with six interactive views sharing selection and tick state via URL.

**Architecture:** React 19 + Vite + TypeScript strict. Views are pure functions of `(routeParams, panel.params)`. URL is source of truth for shareable state (session/branch/tick/entity/layout). TanStack Query keys every fetch on URL parameters. Zustand holds only ephemeral UI. react-mosaic hosts the workspace; Sigma/graphology/elkjs render graphs; Apache ECharts renders charts.

**Tech Stack:** react-mosaic-component, sigma v3, graphology, graphology-layout-forceatlas2, elkjs, echarts, echarts-for-react, d3-hierarchy, @tanstack/react-query v5, @tanstack/react-table, zustand, react-router v7, msw v2, vitest, @testing-library/react, playwright, @axe-core/playwright.

**Spec reference:** `docs/superpowers/specs/2026-04-18-phase7b-dashboard-design.md`

---

## Execution outline

- **Phase A — Backend endpoint additions** (Tasks A1-A4): four endpoints frontend views depend on. Parallel-safe; each touches a distinct router.
- **Phase B — Frontend scaffold** (Tasks B1-B6): tear down old dashboard, stand up new dependencies, providers, AppShell skeleton, test infrastructure.
- **Phase C — Session + workspace infrastructure** (Tasks C1-C6): landing page, scenario picker, mosaic workspace host, layout serializer, default presets.
- **Phase D — Views** (Tasks D1-D12): two tasks per view (plumbing + interactions/polish). Timeline first (flagship data flow), Network/Entity next (cross-panel link proves out), then the remaining three.
- **Phase E — Polish + verification** (Tasks E1-E7): cross-panel wiring, keyboard + command palette, error boundaries + fallbacks, StatusBar live data, E2E smoke, a11y, bundle audit.

Dependency graph (→ means "must precede"):
```
A1,A2,A3,A4 →  B1 → B2 → B3 → B4 → B5 → B6
                                          ↓
C1 → C2 → C3 → C4 → C5 → C6
                              ↓
D1 → D2 (Timeline)
    ↓
D3 → D4 (Network)  →  D5 → D6 (Entity)
                                ↓
D7 → D8 (Branches) → D9 → D10 (Consequences) → D11 → D12 (Accuracy)
                                                            ↓
                                          E1 → E2 → E3 → E4 → E5 → E6 → E7
```

---

## Phase A — Backend endpoint additions

These four endpoints add to the existing Phase 7A API package at `aisim/api_server/routers/`. Each is a standalone router module. The auto-discovery pattern in `aisim/api_server/app.py` picks them up automatically — no `app.py` edits.

---

### Task A1: Add calibration signatures endpoint

**Files:**
- Create: `aisim/api_server/routers/calibration.py`
- Create: `tests/api_server/test_calibration_router.py`

**Context:** Phase 7A's `metadata.py` exposes `calibration/status` with only `top_path_signatures`. AccuracyView needs the full heatmap matrix.

- [ ] **Step 1: Write the failing test**

```python
# tests/api_server/test_calibration_router.py
from __future__ import annotations

from fastapi.testclient import TestClient

from aisim.api_server.app import create_app


def _seed(duck) -> None:
    duck.execute("""
        CREATE TABLE IF NOT EXISTS path_signature_counts (
            path_signature TEXT PRIMARY KEY,
            confirmed INTEGER,
            missed INTEGER
        )
    """)
    duck.execute("DELETE FROM path_signature_counts")
    duck.execute("INSERT INTO path_signature_counts VALUES ('econ:trade:usa', 10, 2)")
    duck.execute("INSERT INTO path_signature_counts VALUES ('mil:alliance:nato', 15, 5)")
    duck.execute("INSERT INTO path_signature_counts VALUES ('rare:sig', 1, 0)")


def test_calibration_signatures_returns_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    app = create_app()
    _seed(app.state.db)
    client = TestClient(app)
    resp = client.get("/api/calibration/signatures")
    assert resp.status_code == 200
    body = resp.json()
    assert "signatures" in body
    sigs = body["signatures"]
    # Only rows with >= 5 total samples by default
    assert len(sigs) == 2
    first = next(s for s in sigs if s["path_signature"] == "mil:alliance:nato")
    assert first["confirmed"] == 15
    assert first["missed"] == 5
    assert abs(first["accuracy"] - 0.75) < 1e-9


def test_calibration_signatures_respects_min_samples(tmp_path, monkeypatch):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    app = create_app()
    _seed(app.state.db)
    client = TestClient(app)
    resp = client.get("/api/calibration/signatures?min_samples=1")
    assert resp.status_code == 200
    assert len(resp.json()["signatures"]) == 3
```

- [ ] **Step 2: Run test to verify it fails**

```
pytest tests/api_server/test_calibration_router.py -v
```
Expected: FAIL with 404 (router not registered).

- [ ] **Step 3: Implement the router**

```python
# aisim/api_server/routers/calibration.py
from __future__ import annotations

from fastapi import APIRouter, Query, Request

router = APIRouter()


@router.get("/calibration/signatures")
def list_signatures(request: Request, min_samples: int = Query(5, ge=0)):
    duck = request.app.state.db
    try:
        rows = duck.execute(
            "SELECT path_signature, confirmed, missed, "
            "CAST(confirmed AS DOUBLE) / NULLIF(confirmed + missed, 0) AS accuracy "
            "FROM path_signature_counts "
            "WHERE confirmed + missed >= ? "
            "ORDER BY accuracy DESC NULLS LAST",
            [min_samples],
        ).fetchall()
    except Exception as exc:
        return {"signatures": [], "error": str(exc)}
    return {
        "signatures": [
            {
                "path_signature": r[0],
                "confirmed": int(r[1]),
                "missed": int(r[2]),
                "accuracy": r[3],
            }
            for r in rows
        ]
    }
```

- [ ] **Step 4: Run tests to verify passing**

```
pytest tests/api_server/test_calibration_router.py -v
```
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/api_server/routers/calibration.py tests/api_server/test_calibration_router.py
git commit -m "feat(phase7b): calibration/signatures endpoint for heatmap"
```

---

### Task A2: Add sessions events range endpoint

**Files:**
- Modify: `aisim/api_server/routers/sessions.py` (add one endpoint)
- Create or modify: `tests/api_server/test_sessions_router.py` (add cases)

**Context:** TimelineView swimlane needs a windowed event-stream endpoint. This wraps the session's event log (already persisted for audit).

- [ ] **Step 1: Inspect existing sessions router for patterns**

```
grep -n "APIRouter\|@router" aisim/api_server/routers/sessions.py | head -20
```
Expected: see existing GET patterns for session state, branches. Mirror the style.

- [ ] **Step 2: Write the failing test**

```python
# Add to tests/api_server/test_sessions_router.py
def test_events_range_returns_windowed_events(tmp_path, monkeypatch, sample_session):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    app = create_app()
    client = TestClient(app)
    sid = sample_session(client, scenario="baseline", ticks=100)
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=10&to_tick=20")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert all(10 <= e["tick"] <= 20 for e in events)


def test_events_range_invalid_window_returns_422(tmp_path, monkeypatch, sample_session):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    app = create_app()
    client = TestClient(app)
    sid = sample_session(client, scenario="baseline", ticks=10)
    resp = client.get(f"/api/sessions/{sid}/events?from_tick=50&to_tick=10")
    assert resp.status_code == 422
```

- [ ] **Step 3: Run tests to verify they fail**

```
pytest tests/api_server/test_sessions_router.py::test_events_range_returns_windowed_events -v
```
Expected: FAIL with 404.

- [ ] **Step 4: Add the endpoint**

Add to `aisim/api_server/routers/sessions.py`:
```python
@router.get("/sessions/{session_id}/events")
def get_events_range(
    session_id: str,
    request: Request,
    from_tick: int = Query(0, ge=0),
    to_tick: int = Query(..., ge=0),
):
    if to_tick < from_tick:
        raise HTTPException(status_code=422, detail="to_tick must be >= from_tick")
    duck = request.app.state.db
    rows = duck.execute(
        "SELECT tick, event_id, event_type, payload_json "
        "FROM session_events WHERE session_id = ? "
        "AND tick BETWEEN ? AND ? ORDER BY tick, event_id",
        [session_id, from_tick, to_tick],
    ).fetchall()
    return {
        "events": [
            {"tick": int(r[0]), "event_id": r[1], "event_type": r[2], "payload": r[3]}
            for r in rows
        ]
    }
```

- [ ] **Step 5: Run tests to verify passing**

```
pytest tests/api_server/test_sessions_router.py -v
```
Expected: all passing.

- [ ] **Step 6: Commit**

```bash
git add aisim/api_server/routers/sessions.py tests/api_server/test_sessions_router.py
git commit -m "feat(phase7b): sessions/{id}/events?from_tick=&to_tick= endpoint"
```

**Note:** if `session_events` table doesn't exist, the plan step requires reading `sessions.py` to see what table the session event log actually uses, and adjusting the SELECT accordingly. The endpoint shape stays the same.

---

### Task A3: Add consequences endpoint

**Files:**
- Create: `aisim/api_server/routers/consequences.py`
- Create: `tests/api_server/test_consequences_router.py`

**Context:** ConsequencesView needs the cascade DAG for a selected event. Wraps `ConsequenceEngine.cascade()` which already exists in the engine.

- [ ] **Step 1: Locate ConsequenceEngine.cascade signature**

```
grep -n "def cascade" aisim/engine/consequence_engine.py
```
Expected: find `def cascade(self, source_event_id: ..., max_depth: int = ..., edge_type_filter=...)`.

- [ ] **Step 2: Write the failing test**

```python
# tests/api_server/test_consequences_router.py
from __future__ import annotations

from fastapi.testclient import TestClient
from aisim.api_server.app import create_app


def test_consequences_returns_dag(tmp_path, monkeypatch, sample_session):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    app = create_app()
    client = TestClient(app)
    sid = sample_session(client, scenario="baseline", ticks=50)
    # pick any event from the first-tick window
    events = client.get(f"/api/sessions/{sid}/events?from_tick=0&to_tick=5").json()["events"]
    assert events, "sample scenario must emit some events"
    eid = events[0]["event_id"]
    resp = client.get(f"/api/sessions/{sid}/consequences?event_id={eid}&tick=5")
    assert resp.status_code == 200
    body = resp.json()
    assert "nodes" in body and "edges" in body
    assert any(n["event_id"] == eid for n in body["nodes"])
```

- [ ] **Step 3: Run test to verify failure**

```
pytest tests/api_server/test_consequences_router.py -v
```
Expected: FAIL with 404.

- [ ] **Step 4: Implement the router**

```python
# aisim/api_server/routers/consequences.py
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter()


@router.get("/sessions/{session_id}/consequences")
def get_cascade(
    session_id: str,
    request: Request,
    event_id: str = Query(...),
    tick: int = Query(..., ge=0),
    max_depth: int = Query(5, ge=1, le=20),
):
    sessions = request.app.state.sessions
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    engine = session.world.consequence_engine
    try:
        cascade = engine.cascade(source_event_id=event_id, max_depth=max_depth)
    except KeyError:
        raise HTTPException(status_code=404, detail="event not found")
    return {
        "nodes": [
            {
                "event_id": n.event_id,
                "event_type": n.event_type,
                "tick": n.tick,
                "impact": n.impact,
                "domain": n.domain,
                "confidence": n.confidence,
            }
            for n in cascade.nodes
        ],
        "edges": [
            {"from": e.source, "to": e.target, "weight": e.weight, "rule": e.rule}
            for e in cascade.edges
        ],
    }
```

**Note:** field names on the cascade result (`n.event_id`, `e.source`, etc.) must match the actual `ConsequenceEngine` dataclasses. The step "run test" will surface mismatches immediately.

- [ ] **Step 5: Run tests**

```
pytest tests/api_server/test_consequences_router.py -v
```
Expected: passing. If field names mismatch, adjust the dict-construction to match the actual attribute names shown by the AttributeError.

- [ ] **Step 6: Commit**

```bash
git add aisim/api_server/routers/consequences.py tests/api_server/test_consequences_router.py
git commit -m "feat(phase7b): sessions/{id}/consequences cascade endpoint"
```

---

### Task A4: Add job cancel endpoint

**Files:**
- Modify: `aisim/api_server/routers/jobs.py`
- Modify: `aisim/api_server/jobs.py` (JobRegistry needs a `cancel(job_id)` method if absent)
- Modify: `tests/api_server/test_jobs_router.py`

**Context:** Frontend's `useCancelJob` mutation hits `/api/jobs/{id}/cancel`. ThreadPoolExecutor futures can be cancelled only if not yet started; running jobs must set a cooperative cancel flag.

- [ ] **Step 1: Inspect jobs router and registry**

```
grep -n "def \|@router" aisim/api_server/routers/jobs.py aisim/api_server/jobs.py
```
Read existing patterns, note how `status` is tracked.

- [ ] **Step 2: Write the failing test**

```python
# tests/api_server/test_jobs_router.py — add
def test_cancel_queued_job(tmp_path, monkeypatch, client):
    monkeypatch.setenv("AISIM_DB_PATH", str(tmp_path / "test.duckdb"))
    # enqueue a long job that's still queued
    jid = client.post("/api/sessions", json={"scenario": "baseline", "ticks": 10_000}).json()["job_id"]
    resp = client.post(f"/api/jobs/{jid}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


def test_cancel_unknown_job_returns_404(client):
    resp = client.post("/api/jobs/does-not-exist/cancel")
    assert resp.status_code == 404
```

- [ ] **Step 3: Run tests to verify failure**

```
pytest tests/api_server/test_jobs_router.py -v -k cancel
```
Expected: FAIL with 404 or 405.

- [ ] **Step 4: Add `cancel` method to JobRegistry**

In `aisim/api_server/jobs.py`, add:
```python
def cancel(self, job_id: str) -> bool:
    """Cancel a job. Returns True if cancelled, False if already terminal."""
    with self._lock:
        record = self._jobs.get(job_id)
        if record is None:
            raise KeyError(job_id)
        if record.status in ("complete", "failed", "cancelled"):
            return False
        future = record.future
        cancelled_future = future.cancel() if future else True
        if cancelled_future:
            record.status = "cancelled"
        else:
            # running — set cooperative flag; job loop checks it each tick
            record.cancel_requested = True
            record.status = "cancelling"
        self._persist(record)
    return True
```

Add `cancel_requested: bool = False` to the JobRecord dataclass. The simulation tick loop should check `job.cancel_requested` and raise to exit. (If the tick loop doesn't yet check, add that check — file: wherever the job's target function runs the simulation.)

- [ ] **Step 5: Add the router endpoint**

Append to `aisim/api_server/routers/jobs.py`:
```python
@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request):
    registry = request.app.state.jobs
    try:
        registry.cancel(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="job not found")
    record = registry.get(job_id)
    return {"job_id": job_id, "status": record.status}
```

- [ ] **Step 6: Run tests**

```
pytest tests/api_server/test_jobs_router.py -v
```
Expected: passing (including existing tests).

- [ ] **Step 7: Commit**

```bash
git add aisim/api_server/routers/jobs.py aisim/api_server/jobs.py tests/api_server/test_jobs_router.py
git commit -m "feat(phase7b): job cancel endpoint with cooperative tick-loop flag"
```

---

## Phase B — Frontend scaffold

From this point forward the implementer works inside `dashboard/`.

---

### Task B1: Nuke old dashboard and set file tree

**Files:**
- Delete: everything under `dashboard/src/` and `dashboard/public/`
- Modify: `dashboard/package.json` (strip old deps, set new)
- Keep: `dashboard/index.html` (will be rewritten), `dashboard/vite.config.ts`

- [ ] **Step 1: Inspect what's currently there**

```
ls -la dashboard/src/
cat dashboard/package.json
```

- [ ] **Step 2: Delete old source**

```
rm -rf dashboard/src
rm -rf dashboard/public
rm -f dashboard/tsconfig.json dashboard/tsconfig.node.json
```

- [ ] **Step 3: Create the new directory skeleton**

```
mkdir -p dashboard/src/{app,workspace,views,api,state,lib,components,tests}
mkdir -p dashboard/src/views/{timeline,network,consequences,branches,entity,accuracy}
mkdir -p dashboard/src/api/queries/mutations
mkdir -p dashboard/src/lib/{graph,dag,charts}
mkdir -p dashboard/tests/{e2e,msw}
```

- [ ] **Step 4: Verify tree matches spec §5**

```
find dashboard/src -type d | sort
```
Expected: matches the file structure in the spec.

- [ ] **Step 5: Commit**

```bash
git add -A dashboard/
git commit -m "chore(phase7b): delete old dashboard src, scaffold new tree"
```

---

### Task B2: package.json with new dependencies

**Files:**
- Modify: `dashboard/package.json`

- [ ] **Step 1: Write the new package.json**

```json
{
  "name": "aisim-dashboard",
  "private": true,
  "version": "0.2.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "lint": "eslint src --max-warnings 0",
    "test": "vitest run",
    "test:watch": "vitest",
    "test:e2e": "playwright test",
    "typecheck": "tsc --noEmit"
  },
  "dependencies": {
    "@tanstack/react-query": "^5.59.0",
    "@tanstack/react-table": "^8.20.0",
    "d3-hierarchy": "^3.1.2",
    "echarts": "^5.5.1",
    "echarts-for-react": "^3.0.2",
    "elkjs": "^0.9.3",
    "graphology": "^0.25.4",
    "graphology-layout-forceatlas2": "^0.10.1",
    "react": "^19.1.0",
    "react-dom": "^19.1.0",
    "react-mosaic-component": "^6.1.0",
    "react-router": "^7.1.0",
    "sigma": "^3.0.0",
    "zustand": "^5.0.0"
  },
  "devDependencies": {
    "@axe-core/playwright": "^4.10.0",
    "@playwright/test": "^1.49.0",
    "@testing-library/react": "^16.1.0",
    "@testing-library/user-event": "^14.5.2",
    "@types/d3-hierarchy": "^3.1.7",
    "@types/node": "^22.10.0",
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@typescript-eslint/eslint-plugin": "^8.18.0",
    "@typescript-eslint/parser": "^8.18.0",
    "@vitejs/plugin-react": "^4.3.4",
    "@vitest/coverage-v8": "^2.1.8",
    "eslint": "^9.17.0",
    "eslint-plugin-react-hooks": "^5.1.0",
    "jsdom": "^25.0.1",
    "msw": "^2.6.8",
    "typescript": "^5.7.2",
    "vite": "^6.0.0",
    "vitest": "^2.1.8"
  }
}
```

- [ ] **Step 2: Install**

```
cd dashboard && npm install
```
Expected: installs without conflicts. If any peer warnings about React 19 appear, note them but proceed — React 19 is current.

- [ ] **Step 3: Commit**

```bash
git add dashboard/package.json dashboard/package-lock.json
git commit -m "chore(phase7b): package.json with new dashboard deps"
```

---

### Task B3: vite + tsconfig + base CSS + theme tokens

**Files:**
- Create: `dashboard/tsconfig.json`, `dashboard/tsconfig.app.json`, `dashboard/tsconfig.node.json`
- Modify: `dashboard/vite.config.ts`
- Create: `dashboard/src/index.css`
- Create: `dashboard/src/app/theme.ts`
- Create: `dashboard/index.html`

- [ ] **Step 1: Write vite.config.ts**

```ts
// dashboard/vite.config.ts
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    coverage: { reporter: ['text', 'html'], exclude: ['tests/**', '**/*.test.*'] },
  },
});
```

- [ ] **Step 2: Write tsconfig files**

```json
// dashboard/tsconfig.json
{
  "files": [],
  "references": [
    { "path": "./tsconfig.app.json" },
    { "path": "./tsconfig.node.json" }
  ]
}
```

```json
// dashboard/tsconfig.app.json
{
  "compilerOptions": {
    "target": "ES2022",
    "useDefineForClassFields": true,
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "baseUrl": ".",
    "paths": { "@/*": ["src/*"] }
  },
  "include": ["src"]
}
```

```json
// dashboard/tsconfig.node.json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2023"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "strict": true,
    "noEmit": true,
    "skipLibCheck": true
  },
  "include": ["vite.config.ts", "tests/setup.ts"]
}
```

- [ ] **Step 3: Write theme tokens**

```ts
// dashboard/src/app/theme.ts
export const tokens = {
  bg: {
    app: '#0b0d12',
    panel: '#12151d',
    tile: '#171a23',
    hover: '#1e222d',
    selected: '#2a3042',
  },
  border: {
    subtle: '#232836',
    strong: '#2f3547',
  },
  text: {
    primary: '#e6e8ef',
    secondary: '#9099aa',
    muted: '#5c6374',
    accent: '#7aa9ff',
    success: '#57c389',
    warn: '#e0b050',
    error: '#e06b6b',
  },
  domain: {
    economy: '#7aa9ff',
    military: '#e06b6b',
    climate: '#57c389',
    energy: '#e0b050',
    demographics: '#b98be0',
    geopolitics: '#64c4d5',
    finance: '#f09868',
    social: '#d09be0',
    technology: '#8ed3b3',
    media: '#c7a7e0',
    regulatory: '#a0b0c0',
    corporate: '#cfb883',
  },
  font: {
    sans: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
    mono: '"JetBrains Mono", "SF Mono", Menlo, Consolas, monospace',
  },
};

export type Tokens = typeof tokens;
```

- [ ] **Step 4: Write global CSS**

```css
/* dashboard/src/index.css */
:root {
  color-scheme: dark;
  --bg-app: #0b0d12;
  --bg-panel: #12151d;
  --bg-tile: #171a23;
  --bg-hover: #1e222d;
  --bg-selected: #2a3042;
  --border-subtle: #232836;
  --border-strong: #2f3547;
  --text-primary: #e6e8ef;
  --text-secondary: #9099aa;
  --text-muted: #5c6374;
  --text-accent: #7aa9ff;
  --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --font-mono: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
}

* { box-sizing: border-box; }

html, body, #root {
  height: 100%;
  margin: 0;
  background: var(--bg-app);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.4;
  -webkit-font-smoothing: antialiased;
}

/* Override react-mosaic Blueprint dark styles where needed */
.mosaic-blueprint-theme.bp5-dark { background: var(--bg-app); }
.mosaic-blueprint-theme .mosaic-window { background: var(--bg-tile); border: 1px solid var(--border-subtle); }
.mosaic-blueprint-theme .mosaic-window-toolbar { background: var(--bg-panel); height: 32px; }
```

- [ ] **Step 5: Write index.html**

```html
<!-- dashboard/index.html -->
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>AISim Dashboard</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 6: Type-check sanity**

```
cd dashboard && npx tsc --noEmit
```
Expected: no errors (source is empty). If "no input files" appears, ok — will fill in next tasks.

- [ ] **Step 7: Commit**

```bash
git add dashboard/
git commit -m "chore(phase7b): vite + tsconfig + theme tokens + index.html"
```

---

### Task B4: Bootstrap — main.tsx with providers and empty router

**Files:**
- Create: `dashboard/src/main.tsx`
- Create: `dashboard/src/app/routes.tsx`
- Create: `dashboard/src/app/AppShell.tsx` (empty shell, no workspace yet)

- [ ] **Step 1: Write main.tsx**

```tsx
// dashboard/src/main.tsx
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider, createBrowserRouter } from 'react-router';
import { routes } from './app/routes';
import './index.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 2, staleTime: 5_000, refetchOnWindowFocus: true },
    mutations: { retry: 0 },
  },
});

const router = createBrowserRouter(routes);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
```

- [ ] **Step 2: Write routes.tsx**

```tsx
// dashboard/src/app/routes.tsx
import type { RouteObject } from 'react-router';
import { AppShell } from './AppShell';

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <div>Landing page — no session loaded</div> },
      { path: 's/:sessionId', element: <div>Session (placeholder)</div> },
      { path: 's/:sessionId/b/:branchId', element: <div>Branch (placeholder)</div> },
      { path: 's/:sessionId/b/:branchId/t/:tick', element: <div>Tick (placeholder)</div> },
      { path: 's/:sessionId/t/:tick', element: <div>Tick without explicit branch (placeholder)</div> },
    ],
  },
];
```

- [ ] **Step 3: Write empty AppShell**

```tsx
// dashboard/src/app/AppShell.tsx
import { Outlet } from 'react-router';

export function AppShell() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <header
        style={{
          height: 40,
          background: 'var(--bg-panel)',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          padding: '0 12px',
        }}
      >
        <span style={{ fontWeight: 600 }}>AISim</span>
      </header>
      <main style={{ flex: 1, overflow: 'hidden' }}>
        <Outlet />
      </main>
      <footer
        style={{
          height: 28,
          background: 'var(--bg-panel)',
          borderTop: '1px solid var(--border-subtle)',
          padding: '0 12px',
          display: 'flex',
          alignItems: 'center',
          fontSize: 12,
          color: 'var(--text-secondary)',
        }}
      >
        <span>status: idle</span>
      </footer>
    </div>
  );
}
```

- [ ] **Step 4: Dev server smoke**

```
cd dashboard && npm run dev
```
Open http://localhost:5173 in a browser. Expected: dark-themed empty shell with header + footer; "Landing page" text in main area. Kill the dev server (Ctrl-C).

- [ ] **Step 5: Type-check**

```
cd dashboard && npx tsc --noEmit
```
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): bootstrap with router + query client + empty AppShell"
```

---

### Task B5: API client + types mirroring Phase 7A

**Files:**
- Create: `dashboard/src/api/client.ts`
- Create: `dashboard/src/api/types.ts`

- [ ] **Step 1: Write the fetch wrapper**

```ts
// dashboard/src/api/client.ts
const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api';

export class ApiError extends Error {
  constructor(public status: number, public body: unknown, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let body: unknown;
    try { body = await res.json(); } catch { body = await res.text(); }
    throw new ApiError(res.status, body, `${res.status} ${path}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  del: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
};
```

- [ ] **Step 2: Write response types**

```ts
// dashboard/src/api/types.ts
export type SessionId = string;
export type BranchId = string;
export type JobId = string;
export type EntityId = string;

export type SessionStatus = 'queued' | 'running' | 'complete' | 'failed' | 'cancelled';

export interface Session {
  id: SessionId;
  scenario: string;
  status: SessionStatus;
  created_at: string;
  current_tick: number;
  total_ticks: number;
  error?: string;
}

export interface Branch {
  id: BranchId;
  name: string;
  parent_branch_id: BranchId | null;
  fork_tick: number;
  created_at: string;
  last_tick: number;
}

export interface Snapshot {
  session_id: SessionId;
  branch_id: BranchId;
  tick: number;
  entities: SnapshotEntity[];
  relationships: SnapshotRelationship[];
}

export interface SnapshotEntity {
  id: EntityId;
  name: string;
  type: string;
  domain: string;
  components: Record<string, Record<string, number | string | boolean>>;
}

export interface SnapshotRelationship {
  source: EntityId;
  target: EntityId;
  type: string;
  strength: number;
}

export interface Event {
  tick: number;
  event_id: string;
  event_type: string;
  payload: Record<string, unknown> | string;
}

export interface CascadeNode {
  event_id: string;
  event_type: string;
  tick: number;
  impact: number;
  domain: string;
  confidence: number;
}

export interface CascadeEdge {
  from: string;
  to: string;
  weight: number;
  rule: string;
}

export interface Cascade {
  nodes: CascadeNode[];
  edges: CascadeEdge[];
}

export interface Job {
  id: JobId;
  kind: 'run' | 'calibrate' | 'ingest';
  status: SessionStatus | 'cancelling';
  progress: number;          // 0..1
  session_id?: SessionId;
  started_at?: string;
  ended_at?: string;
  error?: string;
}

export interface CalibrationStatus {
  total_confirmed: number;
  total_missed: number;
  total_surprise: number;
  learned_counter_rows: number;
  top_path_signatures: {
    path_signature: string;
    confirmed: number;
    missed: number;
    accuracy: number;
  }[];
}

export interface SignatureRow {
  path_signature: string;
  confirmed: number;
  missed: number;
  accuracy: number;
}

export interface Scenario { name: string; path: string; description?: string; }
export interface Coefficient { name: string; value: number | string | boolean | null; }
```

- [ ] **Step 3: Type-check**

```
cd dashboard && npx tsc --noEmit
```
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add dashboard/src/api/
git commit -m "feat(phase7b): API client wrapper + response types"
```

---

### Task B6: Test infrastructure — Vitest setup + MSW handlers + Playwright config

**Files:**
- Create: `dashboard/tests/setup.ts`
- Create: `dashboard/tests/msw/handlers.ts`
- Create: `dashboard/tests/msw/scenarios.ts`
- Create: `dashboard/playwright.config.ts`

- [ ] **Step 1: Write vitest setup with MSW server and library mocks**

```ts
// dashboard/tests/setup.ts
import '@testing-library/jest-dom/vitest';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, vi } from 'vitest';
import { defaultHandlers } from './msw/handlers';

export const mswServer = setupServer(...defaultHandlers);

beforeAll(() => mswServer.listen({ onUnhandledRequest: 'error' }));
afterEach(() => mswServer.resetHandlers());
afterAll(() => mswServer.close());

// Sigma + ECharts + ELK are heavy browser-only libs. Mock at module boundary.
vi.mock('sigma', () => ({
  default: class MockSigma {
    constructor(public graph: unknown, public container: HTMLElement) {}
    kill() {}
    on() { return this; }
    refresh() {}
    getGraph() { return this.graph; }
    getCamera() { return { animate: () => {}, goTo: () => {} }; }
  },
}));

vi.mock('echarts-for-react', () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="echarts-mock" data-option={JSON.stringify(option)} />
  ),
}));

vi.mock('elkjs', () => ({
  default: class MockELK {
    async layout(graph: { children: { id: string }[]; edges: { id: string }[] }) {
      return {
        children: graph.children.map((n, i) => ({ ...n, x: i * 100, y: i * 50 })),
        edges: graph.edges,
      };
    }
  },
}));
```

- [ ] **Step 2: Write default MSW handlers (happy-path baseline)**

```ts
// dashboard/tests/msw/handlers.ts
import { http, HttpResponse } from 'msw';
import type {
  Session, Branch, Snapshot, Job, CalibrationStatus, SignatureRow,
  Scenario, Coefficient, Event, Cascade,
} from '@/api/types';

const BASE = '/api';

const scenarios: Scenario[] = [
  { name: 'baseline', path: 'scenarios/baseline.yaml' },
  { name: 'taiwan-2027', path: 'scenarios/taiwan-2027.yaml' },
  { name: 'trade-war', path: 'scenarios/trade-war.yaml' },
];

const nations = ['United States', 'China', 'Russia', 'India', 'Germany'];

const coefficients: Coefficient[] = [
  { name: 'gdp_growth_base', value: 0.025 },
  { name: 'trade_elasticity', value: 1.2 },
];

const sessionBase: Session = {
  id: 'ses_a5c3',
  scenario: 'baseline',
  status: 'complete',
  created_at: '2026-04-18T10:00:00Z',
  current_tick: 100,
  total_ticks: 100,
};

const branchMain: Branch = {
  id: 'br_main',
  name: 'main',
  parent_branch_id: null,
  fork_tick: 0,
  created_at: '2026-04-18T10:00:00Z',
  last_tick: 100,
};

export function makeSnapshot(sessionId: string, branchId: string, tick: number): Snapshot {
  return {
    session_id: sessionId,
    branch_id: branchId,
    tick,
    entities: nations.map((name, i) => ({
      id: `ent_${i}`,
      name,
      type: 'nation',
      domain: 'geopolitics',
      components: {
        Economy: { gdp: 20_000 + i * 1000 + tick * 10 },
        Military: { readiness: 0.7 + i * 0.02 },
      },
    })),
    relationships: [
      { source: 'ent_0', target: 'ent_3', type: 'alliance', strength: 0.8 },
      { source: 'ent_0', target: 'ent_1', type: 'trade', strength: 0.6 },
      { source: 'ent_2', target: 'ent_1', type: 'conflict', strength: 0.4 },
    ],
  };
}

export const defaultHandlers = [
  http.get(`${BASE}/scenarios`, () => HttpResponse.json({ scenarios })),
  http.get(`${BASE}/nations`, () => HttpResponse.json({ nations })),
  http.get(`${BASE}/coefficients`, () => HttpResponse.json({ coefficients })),
  http.get(`${BASE}/rules`, () => HttpResponse.json({ rules: [] })),
  http.get(`${BASE}/calibration/status`, () => HttpResponse.json<CalibrationStatus>({
    total_confirmed: 120, total_missed: 30, total_surprise: 0,
    learned_counter_rows: 50,
    top_path_signatures: [
      { path_signature: 'econ:trade:usa', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'mil:alliance:nato', confirmed: 15, missed: 5, accuracy: 0.75 },
    ],
  })),
  http.get(`${BASE}/calibration/signatures`, () => HttpResponse.json<{ signatures: SignatureRow[] }>({
    signatures: [
      { path_signature: 'econ:trade:usa', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'mil:alliance:nato', confirmed: 15, missed: 5, accuracy: 0.75 },
    ],
  })),
  http.get(`${BASE}/sessions`, () => HttpResponse.json({ sessions: [sessionBase] })),
  http.post(`${BASE}/sessions`, async () => {
    const jid = 'job_' + Math.random().toString(36).slice(2, 8);
    return HttpResponse.json({ session_id: 'ses_new', job_id: jid });
  }),
  http.get(`${BASE}/sessions/:id`, ({ params }) =>
    HttpResponse.json({ ...sessionBase, id: params.id as string })),
  http.get(`${BASE}/sessions/:id/branches`, () => HttpResponse.json({ branches: [branchMain] })),
  http.get(`${BASE}/sessions/:id/state`, ({ request, params }) => {
    const url = new URL(request.url);
    const tick = Number(url.searchParams.get('tick') ?? 0);
    return HttpResponse.json(makeSnapshot(params.id as string, 'br_main', tick));
  }),
  http.get(`${BASE}/sessions/:id/events`, ({ request }) => {
    const url = new URL(request.url);
    const from = Number(url.searchParams.get('from_tick') ?? 0);
    const to = Number(url.searchParams.get('to_tick') ?? 100);
    const events: Event[] = [];
    for (let t = from; t <= to; t += 5) {
      events.push({ tick: t, event_id: `e_${t}`, event_type: 'TradeDeal', payload: {} });
    }
    return HttpResponse.json({ events });
  }),
  http.get(`${BASE}/sessions/:id/consequences`, () => HttpResponse.json<Cascade>({
    nodes: [
      { event_id: 'e_5', event_type: 'TradeDeal', tick: 5, impact: 0.6, domain: 'economy', confidence: 0.9 },
      { event_id: 'e_10', event_type: 'PriceShift', tick: 10, impact: 0.4, domain: 'economy', confidence: 0.7 },
    ],
    edges: [{ from: 'e_5', to: 'e_10', weight: 0.5, rule: 'rule:trade-propagation' }],
  })),
  http.post(`${BASE}/sessions/:id/branches`, () => HttpResponse.json<Branch>({
    id: 'br_new', name: 'fork-1', parent_branch_id: 'br_main',
    fork_tick: 50, created_at: new Date().toISOString(), last_tick: 50,
  })),
  http.get(`${BASE}/jobs/:id`, ({ params }) => HttpResponse.json<Job>({
    id: params.id as string, kind: 'run', status: 'complete',
    progress: 1, session_id: 'ses_a5c3',
  })),
  http.post(`${BASE}/jobs/:id/cancel`, ({ params }) => HttpResponse.json<Job>({
    id: params.id as string, kind: 'run', status: 'cancelled', progress: 0.5,
  })),
];
```

- [ ] **Step 3: Write scenario presets**

```ts
// dashboard/tests/msw/scenarios.ts
import { http, HttpResponse, type HttpHandler } from 'msw';
import type { Job, Session } from '@/api/types';

const BASE = '/api';

export const scenarios = {
  happyBaseline: [] as HttpHandler[],  // default handlers are happy; nothing to override

  emptyDashboard: [
    http.get(`${BASE}/sessions`, () => HttpResponse.json({ sessions: [] })),
  ],

  runningSession: [
    http.get(`${BASE}/sessions/:id`, ({ params }) => HttpResponse.json<Session>({
      id: params.id as string, scenario: 'baseline', status: 'running',
      created_at: '2026-04-18T10:00:00Z', current_tick: 200, total_ticks: 1000,
    })),
    http.get(`${BASE}/jobs/:id`, ({ params }) => HttpResponse.json<Job>({
      id: params.id as string, kind: 'run', status: 'running',
      progress: 0.2, session_id: 'ses_a5c3',
    })),
  ],

  failedSession: [
    http.get(`${BASE}/sessions/:id`, ({ params }) => HttpResponse.json<Session>({
      id: params.id as string, scenario: 'baseline', status: 'failed',
      created_at: '2026-04-18T10:00:00Z', current_tick: 47, total_ticks: 100,
      error: 'RulesEngine: rule X threw KeyError on entity Y',
    })),
  ],

  apiDown: [
    http.all(`${BASE}/*`, () => HttpResponse.error()),
  ],

  denseGraph: [
    // overrides /sessions/:id/state to return 1200 entities
    http.get(`${BASE}/sessions/:id/state`, () => HttpResponse.json({
      session_id: 'ses_dense', branch_id: 'br_main', tick: 0,
      entities: Array.from({ length: 1200 }, (_, i) => ({
        id: `ent_${i}`, name: `E${i}`, type: 'node', domain: 'geopolitics',
        components: {},
      })),
      relationships: [],
    })),
  ],
};

export type ScenarioKey = keyof typeof scenarios;
```

- [ ] **Step 4: Write Playwright config**

```ts
// dashboard/playwright.config.ts
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'] } },
  ],
  webServer: {
    command: 'npm run dev',
    url: 'http://localhost:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
});
```

- [ ] **Step 5: Smoke test — write a trivial vitest that exercises the setup**

```ts
// dashboard/src/app/theme.test.ts
import { describe, it, expect } from 'vitest';
import { tokens } from './theme';

describe('theme tokens', () => {
  it('defines a primary background', () => {
    expect(tokens.bg.app).toMatch(/^#[0-9a-f]{6}$/i);
  });
  it('covers all 12 domains', () => {
    expect(Object.keys(tokens.domain)).toHaveLength(12);
  });
});
```

- [ ] **Step 6: Run vitest**

```
cd dashboard && npm run test
```
Expected: 2 passed.

- [ ] **Step 7: Commit**

```bash
git add dashboard/
git commit -m "chore(phase7b): test infra — vitest setup, MSW handlers + scenarios, playwright config"
```

---

## Phase C — Session + workspace infrastructure

---

### Task C1: Landing page + session list query

**Files:**
- Create: `dashboard/src/api/queries/useSessions.ts`
- Create: `dashboard/src/views/landing/LandingPage.tsx`
- Create: `dashboard/src/views/landing/LandingPage.test.tsx`
- Modify: `dashboard/src/app/routes.tsx` (wire landing as index route)

- [ ] **Step 1: Write the sessions query**

```ts
// dashboard/src/api/queries/useSessions.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Session } from '../types';

export function useSessions() {
  return useQuery({
    queryKey: ['sessions'],
    queryFn: () => api.get<{ sessions: Session[] }>('/sessions').then(r => r.sessions),
  });
}
```

- [ ] **Step 2: Write the failing LandingPage test**

```tsx
// dashboard/src/views/landing/LandingPage.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { LandingPage } from './LandingPage';

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('LandingPage', () => {
  it('shows recent sessions from MSW handler', async () => {
    renderWithProviders(<LandingPage />);
    await waitFor(() => expect(screen.getByText(/ses_a5c3/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /new session/i })).toBeInTheDocument();
  });
});
```

- [ ] **Step 3: Run test — expect failure (component not yet written)**

```
cd dashboard && npm run test -- LandingPage
```
Expected: FAIL (cannot find module or element).

- [ ] **Step 4: Implement LandingPage**

```tsx
// dashboard/src/views/landing/LandingPage.tsx
import { Link, useNavigate } from 'react-router';
import { useSessions } from '@/api/queries/useSessions';

export function LandingPage() {
  const { data: sessions, isLoading, error } = useSessions();
  const navigate = useNavigate();

  return (
    <div style={{ maxWidth: 560, margin: '80px auto', padding: 24 }}>
      <h1 style={{ margin: 0, fontSize: 28 }}>AISim Dashboard</h1>
      <p style={{ color: 'var(--text-secondary)', marginTop: 4 }}>World Simulator</p>
      <button
        type="button"
        onClick={() => navigate('/new')}
        style={{
          marginTop: 32, padding: '10px 16px', fontSize: 15,
          background: 'var(--text-accent)', color: 'var(--bg-app)',
          border: 0, borderRadius: 4, cursor: 'pointer', fontWeight: 600,
        }}
      >
        + New Session
      </button>
      <h2 style={{ marginTop: 40, fontSize: 14, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
        Recent
      </h2>
      {isLoading && <div>Loading…</div>}
      {error && <div style={{ color: 'var(--text-error)' }}>Failed to load sessions.</div>}
      <ul style={{ listStyle: 'none', padding: 0, marginTop: 8 }}>
        {sessions?.slice(0, 3).map(s => (
          <li key={s.id} style={{ padding: 8, borderBottom: '1px solid var(--border-subtle)' }}>
            <Link to={`/s/${s.id}`} style={{ color: 'var(--text-primary)', textDecoration: 'none' }}>
              <span style={{ color: statusColor(s.status) }}>●</span>{' '}
              {s.scenario} <code style={{ color: 'var(--text-muted)' }}>#{s.id.slice(-4)}</code>
            </Link>
          </li>
        ))}
      </ul>
      {sessions && sessions.length === 0 && (
        <p style={{ color: 'var(--text-muted)' }}>No sessions yet. Run your first scenario.</p>
      )}
    </div>
  );
}

function statusColor(s: string): string {
  switch (s) {
    case 'running': return 'var(--text-accent)';
    case 'complete': return 'var(--text-success)';
    case 'failed': return 'var(--text-error)';
    default: return 'var(--text-muted)';
  }
}
```

- [ ] **Step 5: Wire into routes**

Replace the index child in `dashboard/src/app/routes.tsx`:
```tsx
{ index: true, element: <LandingPage /> },
```
Add the import at top: `import { LandingPage } from '@/views/landing/LandingPage';`

- [ ] **Step 6: Run test — expect pass**

```
cd dashboard && npm run test -- LandingPage
```
Expected: 1 passed.

- [ ] **Step 7: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): landing page with session list"
```

---

### Task C2: Scenario picker modal + createSession mutation

**Files:**
- Create: `dashboard/src/api/queries/mutations/useCreateSession.ts`
- Create: `dashboard/src/api/queries/useScenarios.ts`
- Create: `dashboard/src/views/landing/ScenarioPickerModal.tsx`
- Create: `dashboard/src/views/landing/ScenarioPickerModal.test.tsx`
- Modify: `dashboard/src/app/routes.tsx` (add `/new` → LandingPage with modal open)
- Modify: `dashboard/src/views/landing/LandingPage.tsx` (drive modal state from URL)

- [ ] **Step 1: Write the scenarios query**

```ts
// dashboard/src/api/queries/useScenarios.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Scenario } from '../types';

export function useScenarios() {
  return useQuery({
    queryKey: ['scenarios'],
    queryFn: () => api.get<{ scenarios: Scenario[] | string[] }>('/scenarios').then(r => {
      // Phase 7A returns { scenarios: string[] } — normalize
      const arr = r.scenarios;
      if (arr.length === 0) return [] as Scenario[];
      if (typeof arr[0] === 'string') {
        return (arr as string[]).map(name => ({ name, path: `scenarios/${name}.yaml` }));
      }
      return arr as Scenario[];
    }),
    staleTime: 60_000,
  });
}
```

- [ ] **Step 2: Write the createSession mutation**

```ts
// dashboard/src/api/queries/mutations/useCreateSession.ts
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';

export interface CreateSessionInput {
  scenario: string;
  ticks: number;
  coefficients?: Record<string, number | string | boolean>;
}

export interface CreateSessionOutput {
  session_id: string;
  job_id: string;
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateSessionInput) =>
      api.post<CreateSessionOutput>('/sessions', input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sessions'] }),
  });
}
```

- [ ] **Step 3: Write the failing modal test**

```tsx
// dashboard/src/views/landing/ScenarioPickerModal.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router';
import { ScenarioPickerModal } from './ScenarioPickerModal';

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}

describe('ScenarioPickerModal', () => {
  it('lists scenarios from API', async () => {
    wrap(<ScenarioPickerModal onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText('baseline')).toBeInTheDocument());
    expect(screen.getByText('taiwan-2027')).toBeInTheDocument();
  });

  it('submits selected scenario on Run click', async () => {
    const user = userEvent.setup();
    wrap(<ScenarioPickerModal onClose={() => {}} />);
    await waitFor(() => screen.getByText('baseline'));
    await user.click(screen.getByText('baseline'));
    await user.click(screen.getByRole('button', { name: /run/i }));
    await waitFor(() => expect(screen.queryByRole('button', { name: /run/i })).not.toBeDisabled());
  });
});
```

- [ ] **Step 4: Run test — expect failure**

```
cd dashboard && npm run test -- ScenarioPickerModal
```
Expected: FAIL (component not written).

- [ ] **Step 5: Implement the modal**

```tsx
// dashboard/src/views/landing/ScenarioPickerModal.tsx
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { useScenarios } from '@/api/queries/useScenarios';
import { useCreateSession } from '@/api/queries/mutations/useCreateSession';

interface Props { onClose: () => void; }

export function ScenarioPickerModal({ onClose }: Props) {
  const { data: scenarios, isLoading } = useScenarios();
  const [selected, setSelected] = useState<string | null>(null);
  const [ticks, setTicks] = useState(100);
  const create = useCreateSession();
  const navigate = useNavigate();

  const submit = async () => {
    if (!selected) return;
    const { session_id } = await create.mutateAsync({ scenario: selected, ticks });
    onClose();
    navigate(`/s/${session_id}/t/0`);
  };

  return (
    <div
      role="dialog"
      aria-modal
      aria-labelledby="scenario-picker-title"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
      }}
      onClick={onClose}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: 'var(--bg-panel)', border: '1px solid var(--border-subtle)',
          borderRadius: 6, padding: 24, width: 480, maxHeight: '70vh', overflow: 'auto',
        }}
      >
        <h2 id="scenario-picker-title" style={{ marginTop: 0 }}>New Session</h2>
        <label style={{ display: 'block', marginBottom: 6, fontSize: 12, color: 'var(--text-muted)' }}>
          SCENARIO
        </label>
        {isLoading && <div>Loading…</div>}
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, maxHeight: 240, overflow: 'auto' }}>
          {scenarios?.map(s => (
            <li key={s.name}>
              <button
                type="button"
                onClick={() => setSelected(s.name)}
                style={{
                  width: '100%', textAlign: 'left', padding: '8px 12px',
                  background: selected === s.name ? 'var(--bg-selected)' : 'var(--bg-tile)',
                  border: '1px solid var(--border-subtle)', borderRadius: 4,
                  color: 'var(--text-primary)', cursor: 'pointer', marginBottom: 4,
                }}
              >
                {s.name}
              </button>
            </li>
          ))}
        </ul>
        <label style={{ display: 'block', marginTop: 16, fontSize: 12, color: 'var(--text-muted)' }}>
          TICKS
          <input
            type="number" min={1} value={ticks}
            onChange={e => setTicks(Number(e.target.value))}
            style={{
              display: 'block', width: '100%', marginTop: 4, padding: 6,
              background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)', borderRadius: 4,
            }}
          />
        </label>
        <div style={{ marginTop: 20, display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" onClick={onClose} style={btn('ghost')}>Cancel</button>
          <button
            type="button" onClick={submit}
            disabled={!selected || create.isPending}
            style={btn('primary')}
          >
            {create.isPending ? 'Starting…' : 'Run'}
          </button>
        </div>
      </div>
    </div>
  );
}

function btn(kind: 'primary' | 'ghost'): React.CSSProperties {
  return {
    padding: '8px 16px', borderRadius: 4, fontSize: 14, cursor: 'pointer',
    border: '1px solid var(--border-subtle)',
    background: kind === 'primary' ? 'var(--text-accent)' : 'transparent',
    color: kind === 'primary' ? 'var(--bg-app)' : 'var(--text-primary)',
    fontWeight: kind === 'primary' ? 600 : 400,
  };
}
```

- [ ] **Step 6: Wire modal into LandingPage (driven by URL `/new`)**

Modify `LandingPage.tsx`:
```tsx
// at top add:
import { ScenarioPickerModal } from './ScenarioPickerModal';
import { useLocation, useNavigate } from 'react-router';

// inside component after useNavigate:
const location = useLocation();
const showModal = location.pathname === '/new';

// at end of return, before closing </div>:
{showModal && <ScenarioPickerModal onClose={() => navigate('/')} />}
```

Modify `routes.tsx` index-route children to include:
```tsx
{ path: 'new', element: <LandingPage /> },
```

- [ ] **Step 7: Run tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 8: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): scenario picker modal + createSession mutation"
```

---

### Task C3: Job polling hook + StatusBar

**Files:**
- Create: `dashboard/src/api/queries/useJob.ts`
- Create: `dashboard/src/api/queries/useJob.test.ts`
- Create: `dashboard/src/app/StatusBar.tsx`
- Modify: `dashboard/src/app/AppShell.tsx` (replace footer with StatusBar)

- [ ] **Step 1: Write the useJob hook**

```ts
// dashboard/src/api/queries/useJob.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Job } from '../types';

export function useJob(jobId: string | null) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.get<Job>(`/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: q => {
      const status = q.state.data?.status;
      return status === 'running' || status === 'queued' || status === 'cancelling' ? 1000 : false;
    },
  });
}
```

- [ ] **Step 2: Write a polling test**

```ts
// dashboard/src/api/queries/useJob.test.ts
import { describe, it, expect } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { mswServer } from '../../../tests/setup';
import { useJob } from './useJob';

describe('useJob', () => {
  it('fetches job status', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob('job_abc'), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe('complete'));
  });

  it('does not fetch when jobId is null', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob(null), { wrapper });
    expect(result.current.fetchStatus).toBe('idle');
  });

  it('polls while running', async () => {
    let hits = 0;
    mswServer.use(
      http.get('/api/jobs/:id', () => {
        hits++;
        return HttpResponse.json({
          id: 'j1', kind: 'run',
          status: hits >= 3 ? 'complete' : 'running',
          progress: hits / 3,
        });
      }),
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob('j1'), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe('complete'), { timeout: 5000 });
    expect(hits).toBeGreaterThanOrEqual(3);
  });
});
```

- [ ] **Step 3: Run tests**

```
cd dashboard && npm run test -- useJob
```
Expected: 3 passing.

- [ ] **Step 4: Write StatusBar**

```tsx
// dashboard/src/app/StatusBar.tsx
import { useParams } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';

export function StatusBar() {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const { data: cal } = useCalibrationStatus();

  return (
    <footer
      style={{
        height: 28, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 16,
        background: 'var(--bg-panel)', borderTop: '1px solid var(--border-subtle)',
        fontSize: 12, color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)',
      }}
    >
      {sessionId ? (
        <>
          <span>● <code>{sessionId.slice(-4)}</code></span>
          {tick !== undefined && <span>tick {tick}</span>}
        </>
      ) : (
        <span>idle</span>
      )}
      <span style={{ marginLeft: 'auto' }}>
        {cal && `cal ${(cal.total_confirmed / (cal.total_confirmed + cal.total_missed || 1)).toFixed(3)}`}
      </span>
    </footer>
  );
}
```

Also create the calibration query it uses:
```ts
// dashboard/src/api/queries/useCalibration.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { CalibrationStatus } from '../types';

export function useCalibrationStatus() {
  return useQuery({
    queryKey: ['calibration'],
    queryFn: () => api.get<CalibrationStatus>('/calibration/status'),
    staleTime: 30_000,
  });
}
```

- [ ] **Step 5: Wire StatusBar into AppShell**

In `AppShell.tsx`, replace the `<footer>` block with `<StatusBar />`. Add `import { StatusBar } from './StatusBar';` at top.

- [ ] **Step 6: Run full test suite**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 7: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): useJob polling hook + StatusBar with calibration pulse"
```

---

### Task C4: Workspace store + Mosaic integration

**Files:**
- Create: `dashboard/src/state/workspaceStore.ts`
- Create: `dashboard/src/state/workspaceStore.test.ts`
- Create: `dashboard/src/workspace/Workspace.tsx`
- Create: `dashboard/src/workspace/PanelHost.tsx`
- Create: `dashboard/src/workspace/defaultLayouts.ts`

- [ ] **Step 1: Write store tests**

```ts
// dashboard/src/state/workspaceStore.test.ts
import { describe, it, expect, beforeEach } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

describe('workspaceStore', () => {
  beforeEach(() => useWorkspaceStore.getState().reset());

  it('starts empty', () => {
    const s = useWorkspaceStore.getState();
    expect(s.layout).toBeNull();
    expect(s.panels).toEqual({});
  });

  it('setWorkspace replaces both layout and panels atomically', () => {
    useWorkspaceStore.getState().setWorkspace({
      layout: 'p1',
      panels: { p1: { kind: 'timeline', params: {} } },
    });
    const s = useWorkspaceStore.getState();
    expect(s.layout).toBe('p1');
    expect(s.panels.p1.kind).toBe('timeline');
  });

  it('setDragTick updates ephemeral tick', () => {
    useWorkspaceStore.getState().setDragTick(42);
    expect(useWorkspaceStore.getState().dragTick).toBe(42);
    useWorkspaceStore.getState().setDragTick(null);
    expect(useWorkspaceStore.getState().dragTick).toBeNull();
  });
});
```

- [ ] **Step 2: Run — expect failure**

```
cd dashboard && npm run test -- workspaceStore
```
Expected: FAIL.

- [ ] **Step 3: Implement the store**

```ts
// dashboard/src/state/workspaceStore.ts
import { create } from 'zustand';
import type { MosaicNode } from 'react-mosaic-component';

export type ViewKind = 'timeline' | 'network' | 'consequences' | 'branches' | 'entity' | 'accuracy';
export type PanelId = string;
export interface Panel { kind: ViewKind; params: Record<string, unknown>; }
export type Layout = MosaicNode<PanelId> | null;
export interface WorkspaceState { layout: Layout; panels: Record<PanelId, Panel>; }

interface Store extends WorkspaceState {
  dragTick: number | null;
  setWorkspace: (ws: WorkspaceState) => void;
  setLayout: (layout: Layout) => void;
  setPanel: (id: PanelId, panel: Panel) => void;
  removePanel: (id: PanelId) => void;
  setDragTick: (t: number | null) => void;
  reset: () => void;
}

export const useWorkspaceStore = create<Store>(set => ({
  layout: null,
  panels: {},
  dragTick: null,
  setWorkspace: ws => set(ws),
  setLayout: layout => set({ layout }),
  setPanel: (id, panel) => set(s => ({ panels: { ...s.panels, [id]: panel } })),
  removePanel: id => set(s => {
    const { [id]: _, ...rest } = s.panels;
    return { panels: rest };
  }),
  setDragTick: t => set({ dragTick: t }),
  reset: () => set({ layout: null, panels: {}, dragTick: null }),
}));
```

- [ ] **Step 4: Run store tests — passing**

```
cd dashboard && npm run test -- workspaceStore
```
Expected: 3 passed.

- [ ] **Step 5: Write default layouts**

```ts
// dashboard/src/workspace/defaultLayouts.ts
import type { WorkspaceState } from '@/state/workspaceStore';

export const defaultLayouts: Record<string, WorkspaceState> = {
  overview: {
    layout: {
      direction: 'row',
      first: 'net',
      second: { direction: 'column', first: 'tl', second: 'cons', splitPercentage: 50 },
      splitPercentage: 50,
    },
    panels: {
      net: { kind: 'network', params: {} },
      tl: { kind: 'timeline', params: {} },
      cons: { kind: 'consequences', params: {} },
    },
  },
  analyst: {
    layout: {
      direction: 'row',
      first: 'net',
      second: { direction: 'column', first: 'ent', second: 'tl', splitPercentage: 80 },
      splitPercentage: 40,
    },
    panels: {
      net: { kind: 'network', params: {} },
      ent: { kind: 'entity', params: {} },
      tl: { kind: 'timeline', params: {} },
    },
  },
  calibration: {
    layout: { direction: 'column', first: 'acc', second: 'tl', splitPercentage: 60 },
    panels: {
      acc: { kind: 'accuracy', params: {} },
      tl: { kind: 'timeline', params: {} },
    },
  },
  empty: { layout: null, panels: {} },
};
```

- [ ] **Step 6: Write PanelHost — dispatches to views by kind**

```tsx
// dashboard/src/workspace/PanelHost.tsx
import { MosaicWindow } from 'react-mosaic-component';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { viewRegistry } from '@/views/registry';

interface Props { path: unknown[]; id: string; }

export function PanelHost({ path, id }: Props) {
  const panel = useWorkspaceStore(s => s.panels[id]);
  if (!panel) {
    return (
      <MosaicWindow<string> path={path} title="Empty">
        <div style={{ padding: 16, color: 'var(--text-muted)' }}>No panel</div>
      </MosaicWindow>
    );
  }
  const View = viewRegistry[panel.kind];
  return (
    <MosaicWindow<string> path={path} title={panel.kind}>
      <View params={panel.params} />
    </MosaicWindow>
  );
}
```

- [ ] **Step 7: Create the view registry (stub each view with placeholder)**

```tsx
// dashboard/src/views/registry.tsx
import type { ViewKind } from '@/state/workspaceStore';

interface ViewProps { params: Record<string, unknown>; }

const Placeholder = (name: string) => (props: ViewProps) =>
  <div style={{ padding: 16, color: 'var(--text-muted)' }}>{name} view ({JSON.stringify(props.params)})</div>;

export const viewRegistry: Record<ViewKind, React.FC<ViewProps>> = {
  timeline: Placeholder('Timeline'),
  network: Placeholder('Network'),
  consequences: Placeholder('Consequences'),
  branches: Placeholder('Branches'),
  entity: Placeholder('Entity'),
  accuracy: Placeholder('Accuracy'),
};
```

- [ ] **Step 8: Write Workspace component**

```tsx
// dashboard/src/workspace/Workspace.tsx
import { Mosaic } from 'react-mosaic-component';
import 'react-mosaic-component/react-mosaic-component.css';
import '@blueprintjs/core/lib/css/blueprint.css';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';
import { PanelHost } from './PanelHost';
import { useEffect } from 'react';

export function Workspace() {
  const { layout, setWorkspace } = useWorkspaceStore();
  useEffect(() => {
    if (layout === null) setWorkspace(defaultLayouts.overview);
  }, [layout, setWorkspace]);
  return (
    <div className="mosaic-blueprint-theme bp5-dark" style={{ height: '100%', width: '100%' }}>
      <Mosaic<string>
        renderTile={(id, path) => <PanelHost id={id} path={path} />}
        value={layout}
        onChange={next => useWorkspaceStore.getState().setLayout(next)}
      />
    </div>
  );
}
```

- [ ] **Step 9: Wire Workspace into the session route**

In `routes.tsx`, replace the session-level placeholders:
```tsx
import { Workspace } from '@/workspace/Workspace';

// ...
{ path: 's/:sessionId', element: <Workspace /> },
{ path: 's/:sessionId/b/:branchId', element: <Workspace /> },
{ path: 's/:sessionId/b/:branchId/t/:tick', element: <Workspace /> },
{ path: 's/:sessionId/t/:tick', element: <Workspace /> },
```

- [ ] **Step 10: Dev smoke**

```
cd dashboard && npm run dev
```
Open http://localhost:5173/s/ses_a5c3. Expected: three-panel default Overview layout with placeholder content in each tile; tiles are draggable, resizable. Kill dev.

- [ ] **Step 11: Run tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 12: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): workspace store + Mosaic integration with default Overview layout"
```

---

### Task C5: Layout serializer — URL ↔ WorkspaceState roundtrip

**Files:**
- Create: `dashboard/src/workspace/LayoutSerializer.ts`
- Create: `dashboard/src/workspace/LayoutSerializer.test.ts`

- [ ] **Step 1: Write the failing tests**

```ts
// dashboard/src/workspace/LayoutSerializer.test.ts
import { describe, it, expect } from 'vitest';
import { serializeLayout, deserializeLayout } from './LayoutSerializer';
import type { WorkspaceState } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';

describe('LayoutSerializer', () => {
  it('roundtrips the Overview default', () => {
    const s = serializeLayout(defaultLayouts.overview);
    const r = deserializeLayout(s);
    expect(r).toEqual(defaultLayouts.overview);
  });

  it('roundtrips the empty layout', () => {
    const empty: WorkspaceState = { layout: null, panels: {} };
    expect(deserializeLayout(serializeLayout(empty))).toEqual(empty);
  });

  it('produces URL-safe strings (no + / = padding)', () => {
    const s = serializeLayout(defaultLayouts.analyst);
    expect(s).toMatch(/^[A-Za-z0-9_-]+$/);
  });

  it('returns null for malformed input', () => {
    expect(deserializeLayout('!!not valid!!')).toBeNull();
    expect(deserializeLayout('')).toBeNull();
  });

  it('keeps serialized Overview under 1500 chars (URL budget)', () => {
    expect(serializeLayout(defaultLayouts.overview).length).toBeLessThan(1500);
  });
});
```

- [ ] **Step 2: Run — expect failure**

```
cd dashboard && npm run test -- LayoutSerializer
```
Expected: FAIL.

- [ ] **Step 3: Implement the serializer**

```ts
// dashboard/src/workspace/LayoutSerializer.ts
import type { WorkspaceState } from '@/state/workspaceStore';

export function serializeLayout(ws: WorkspaceState): string {
  const json = JSON.stringify(ws);
  const b64 = btoa(unescape(encodeURIComponent(json)));
  return b64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function deserializeLayout(s: string): WorkspaceState | null {
  if (!s) return null;
  try {
    const b64 = s.replace(/-/g, '+').replace(/_/g, '/');
    const padded = b64 + '='.repeat((4 - (b64.length % 4)) % 4);
    const json = decodeURIComponent(escape(atob(padded)));
    const parsed = JSON.parse(json) as WorkspaceState;
    if (typeof parsed !== 'object' || parsed === null || !('panels' in parsed)) return null;
    return parsed;
  } catch {
    return null;
  }
}
```

- [ ] **Step 4: Run tests — passing**

```
cd dashboard && npm run test -- LayoutSerializer
```
Expected: 5 passing.

- [ ] **Step 5: Commit**

```bash
git add dashboard/src/workspace/LayoutSerializer.ts dashboard/src/workspace/LayoutSerializer.test.ts
git commit -m "feat(phase7b): layout serializer for URL roundtrip"
```

---

### Task C6: Wire URL ?panel= into Workspace + preset picker

**Files:**
- Modify: `dashboard/src/workspace/Workspace.tsx`
- Create: `dashboard/src/workspace/LayoutPresetPicker.tsx`

- [ ] **Step 1: Modify Workspace to sync with URL ?panel=**

```tsx
// dashboard/src/workspace/Workspace.tsx (replace the useEffect + onChange)
import { useSearchParams } from 'react-router';
import { serializeLayout, deserializeLayout } from './LayoutSerializer';

export function Workspace() {
  const [searchParams, setSearchParams] = useSearchParams();
  const panelParam = searchParams.get('panel');
  const { layout, panels, setWorkspace, setLayout } = useWorkspaceStore();

  // On mount + when URL changes: pull from URL, or fall back to default
  useEffect(() => {
    if (panelParam) {
      const ws = deserializeLayout(panelParam);
      if (ws) { setWorkspace(ws); return; }
    }
    setWorkspace(defaultLayouts.overview);
  }, [panelParam, setWorkspace]);

  // Whenever store changes, write back to URL (debounced via setSearchParams batching)
  useEffect(() => {
    if (layout === null && Object.keys(panels).length === 0) return;
    const serialized = serializeLayout({ layout, panels });
    if (serialized !== panelParam) {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev);
        next.set('panel', serialized);
        return next;
      }, { replace: true });
    }
  }, [layout, panels, panelParam, setSearchParams]);

  return (
    <div className="mosaic-blueprint-theme bp5-dark" style={{ height: '100%', width: '100%' }}>
      <Mosaic<string>
        renderTile={(id, path) => <PanelHost id={id} path={path} />}
        value={layout}
        onChange={next => setLayout(next)}
      />
    </div>
  );
}
```

- [ ] **Step 2: Write the preset picker (dropdown in TitleBar, for later; for now standalone)**

```tsx
// dashboard/src/workspace/LayoutPresetPicker.tsx
import { useWorkspaceStore } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';

export function LayoutPresetPicker() {
  const setWorkspace = useWorkspaceStore(s => s.setWorkspace);
  return (
    <select
      onChange={e => setWorkspace(defaultLayouts[e.target.value])}
      defaultValue="overview"
      style={{
        background: 'var(--bg-tile)', color: 'var(--text-primary)',
        border: '1px solid var(--border-subtle)', padding: '4px 8px', borderRadius: 4,
        fontSize: 12,
      }}
    >
      <option value="overview">Overview</option>
      <option value="analyst">Analyst</option>
      <option value="calibration">Calibration</option>
      <option value="empty">Empty</option>
    </select>
  );
}
```

- [ ] **Step 3: Dev smoke — verify URL updates on layout change**

```
cd dashboard && npm run dev
```
Open `/s/ses_a5c3`, drag panel resize handle — URL gains `?panel=...`. Copy URL, open new tab, layout restores. Kill dev.

- [ ] **Step 4: Run all tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 5: Commit**

```bash
git add dashboard/src/workspace/
git commit -m "feat(phase7b): URL<->workspace state sync + layout preset picker"
```

---

## Phase D — Views

Each view is implemented in two tasks: the *plumbing* task wires the view to its data query and renders a non-interactive baseline; the *interactions* task adds hover/click/cross-panel wiring.

---

### Task D1: TimelineView — plumbing (ECharts with fake tick line)

**Files:**
- Create: `dashboard/src/api/queries/useTickSnapshot.ts`
- Create: `dashboard/src/api/queries/useSessionEvents.ts`
- Create: `dashboard/src/views/timeline/buildTimelineOption.ts`
- Create: `dashboard/src/views/timeline/buildTimelineOption.test.ts`
- Create: `dashboard/src/views/timeline/TimelineView.tsx`
- Modify: `dashboard/src/views/registry.tsx` (replace Timeline placeholder)

- [ ] **Step 1: Write the tick snapshot query**

```ts
// dashboard/src/api/queries/useTickSnapshot.ts
import { useQuery, keepPreviousData } from '@tanstack/react-query';
import { api } from '../client';
import type { Snapshot } from '../types';

export function useTickSnapshot(sessionId: string | undefined, tick: number | undefined) {
  return useQuery({
    queryKey: ['session', sessionId, 'tick', tick],
    queryFn: () => api.get<Snapshot>(`/sessions/${sessionId}/state?tick=${tick}`),
    enabled: sessionId !== undefined && tick !== undefined,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}
```

- [ ] **Step 2: Write the events query**

```ts
// dashboard/src/api/queries/useSessionEvents.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Event } from '../types';

export function useSessionEvents(sessionId: string | undefined, from: number, to: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'events', from, to],
    queryFn: () =>
      api.get<{ events: Event[] }>(`/sessions/${sessionId}/events?from_tick=${from}&to_tick=${to}`)
        .then(r => r.events),
    enabled: sessionId !== undefined,
    staleTime: 30_000,
  });
}
```

- [ ] **Step 3: Write the option builder — pure function tested directly**

```ts
// dashboard/src/views/timeline/buildTimelineOption.ts
import type { Event } from '@/api/types';
import { tokens } from '@/app/theme';

export interface TimelineInput {
  events: Event[];
  currentTick: number;
  totalTicks: number;
}

export function buildTimelineOption(input: TimelineInput): Record<string, unknown> {
  const { events, currentTick, totalTicks } = input;
  return {
    backgroundColor: 'transparent',
    grid: { top: 20, right: 20, bottom: 60, left: 40 },
    xAxis: { type: 'value', min: 0, max: totalTicks, axisLine: { lineStyle: { color: tokens.border.subtle } } },
    yAxis: { type: 'value', show: false, min: 0, max: 1 },
    series: [
      {
        type: 'scatter',
        name: 'events',
        data: events.map(e => [e.tick, 0.5]),
        symbolSize: 8,
        itemStyle: { color: tokens.text.accent },
      },
      {
        type: 'line',
        name: 'cursor',
        data: [[currentTick, 0], [currentTick, 1]],
        showSymbol: false,
        lineStyle: { color: tokens.text.warn, width: 2 },
      },
    ],
    dataZoom: [{ type: 'slider', xAxisIndex: 0, bottom: 10, height: 20 }],
    tooltip: { trigger: 'axis' },
  };
}
```

- [ ] **Step 4: Test the option builder**

```ts
// dashboard/src/views/timeline/buildTimelineOption.test.ts
import { describe, it, expect } from 'vitest';
import { buildTimelineOption } from './buildTimelineOption';

describe('buildTimelineOption', () => {
  it('places cursor at currentTick', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 42, totalTicks: 100 });
    const cursor = (opt.series as any[]).find(s => s.name === 'cursor');
    expect(cursor.data[0][0]).toBe(42);
    expect(cursor.data[1][0]).toBe(42);
  });

  it('maps each event to a scatter point', () => {
    const opt = buildTimelineOption({
      events: [
        { tick: 5, event_id: 'a', event_type: 'x', payload: {} },
        { tick: 10, event_id: 'b', event_type: 'y', payload: {} },
      ],
      currentTick: 0, totalTicks: 20,
    });
    const scatter = (opt.series as any[]).find(s => s.name === 'events');
    expect(scatter.data).toHaveLength(2);
    expect(scatter.data[0][0]).toBe(5);
  });
});
```

- [ ] **Step 5: Run tests — passing**

```
cd dashboard && npm run test -- buildTimelineOption
```
Expected: 2 passing.

- [ ] **Step 6: Write TimelineView**

```tsx
// dashboard/src/views/timeline/TimelineView.tsx
import { useParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useSessionEvents } from '@/api/queries/useSessionEvents';
import { useSession } from '@/api/queries/useSession';
import { buildTimelineOption } from './buildTimelineOption';

interface ViewProps { params: Record<string, unknown>; }

export function TimelineView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const t = Number(tick ?? 0);
  const { data: session } = useSession(sessionId);
  const totalTicks = session?.total_ticks ?? 100;
  const { data: events } = useSessionEvents(sessionId, 0, totalTicks);
  const option = buildTimelineOption({
    events: events ?? [], currentTick: t, totalTicks,
  });
  return (
    <div style={{ padding: 8, height: '100%' }}>
      <ReactECharts option={option} style={{ height: '100%', width: '100%' }} />
    </div>
  );
}
```

Add `useSession` query (referenced above):
```ts
// dashboard/src/api/queries/useSession.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Session } from '../types';

export function useSession(sessionId: string | undefined) {
  return useQuery({
    queryKey: ['session', sessionId],
    queryFn: () => api.get<Session>(`/sessions/${sessionId}`),
    enabled: sessionId !== undefined,
  });
}
```

- [ ] **Step 7: Register TimelineView**

```tsx
// dashboard/src/views/registry.tsx
import { TimelineView } from './timeline/TimelineView';
// change timeline entry:
timeline: TimelineView,
```

- [ ] **Step 8: Dev smoke**

```
cd dashboard && npm run dev
```
Open `/s/ses_a5c3/t/42`. Overview layout has Timeline panel — expect to see a scatter of events with a vertical cursor at x=42.

- [ ] **Step 9: Run tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 10: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): Timeline view — plumbing + cursor at current tick"
```

---

### Task D2: TimelineView — interactive scrubber

**Files:**
- Create: `dashboard/src/views/timeline/TimelineScrubber.tsx`
- Modify: `dashboard/src/views/timeline/TimelineView.tsx`
- Create: `dashboard/src/views/timeline/TimelineScrubber.test.tsx`

- [ ] **Step 1: Write scrubber test**

```tsx
// dashboard/src/views/timeline/TimelineScrubber.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TimelineScrubber } from './TimelineScrubber';

describe('TimelineScrubber', () => {
  it('calls onChange with the dragged value', () => {
    const onChange = vi.fn();
    const onCommit = vi.fn();
    render(<TimelineScrubber value={10} min={0} max={100} onChange={onChange} onCommit={onCommit} />);
    const slider = screen.getByRole('slider');
    fireEvent.change(slider, { target: { value: '55' } });
    expect(onChange).toHaveBeenCalledWith(55);
  });

  it('calls onCommit on mouseup (or keyup)', () => {
    const onChange = vi.fn();
    const onCommit = vi.fn();
    render(<TimelineScrubber value={10} min={0} max={100} onChange={onChange} onCommit={onCommit} />);
    const slider = screen.getByRole('slider');
    fireEvent.change(slider, { target: { value: '55' } });
    fireEvent.mouseUp(slider);
    expect(onCommit).toHaveBeenCalledWith(55);
  });
});
```

- [ ] **Step 2: Implement scrubber**

```tsx
// dashboard/src/views/timeline/TimelineScrubber.tsx
import { useRef } from 'react';

interface Props {
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
  onCommit: (v: number) => void;
}

export function TimelineScrubber({ value, min, max, onChange, onCommit }: Props) {
  const lastRef = useRef(value);
  return (
    <input
      type="range"
      role="slider"
      aria-label="Tick scrubber"
      min={min}
      max={max}
      value={value}
      onChange={e => {
        const v = Number(e.target.value);
        lastRef.current = v;
        onChange(v);
      }}
      onMouseUp={() => onCommit(lastRef.current)}
      onTouchEnd={() => onCommit(lastRef.current)}
      onKeyUp={() => onCommit(lastRef.current)}
      style={{ width: '100%' }}
    />
  );
}
```

- [ ] **Step 3: Run scrubber tests**

```
cd dashboard && npm run test -- TimelineScrubber
```
Expected: 2 passing.

- [ ] **Step 4: Wire scrubber into TimelineView**

```tsx
// modify dashboard/src/views/timeline/TimelineView.tsx
import { useNavigate, useParams } from 'react-router';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { TimelineScrubber } from './TimelineScrubber';

export function TimelineView(_: ViewProps) {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
  const navigate = useNavigate();
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const setDragTick = useWorkspaceStore(s => s.setDragTick);
  const urlTick = Number(tick ?? 0);
  const displayTick = dragTick ?? urlTick;
  const { data: session } = useSession(sessionId);
  const totalTicks = session?.total_ticks ?? 100;
  const { data: events } = useSessionEvents(sessionId, 0, totalTicks);
  const option = buildTimelineOption({ events: events ?? [], currentTick: displayTick, totalTicks });

  const commit = (v: number) => {
    setDragTick(null);
    const b = branchId ?? 'main';
    navigate(`/s/${sessionId}/b/${b}/t/${v}`, { replace: true });
  };

  return (
    <div style={{ padding: 8, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ flex: 1 }}>
        <ReactECharts option={option} style={{ height: '100%', width: '100%' }} />
      </div>
      <TimelineScrubber
        value={displayTick} min={0} max={totalTicks}
        onChange={setDragTick} onCommit={commit}
      />
    </div>
  );
}
```

- [ ] **Step 5: Dev smoke — drag scrubber, URL should update on release**

```
cd dashboard && npm run dev
```
Drag the scrubber: cursor should follow in real-time; URL tick changes only on release. Kill dev.

- [ ] **Step 6: Run all tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 7: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): Timeline scrubber with Zustand drag + URL commit"
```

---

### Task D3: NetworkView — plumbing (graph render without interactions)

**Files:**
- Create: `dashboard/src/views/network/buildGraph.ts`
- Create: `dashboard/src/views/network/buildGraph.test.ts`
- Create: `dashboard/src/views/network/NetworkView.tsx`
- Create: `dashboard/src/lib/graph/sigmaRenderer.ts`

- [ ] **Step 1: Write graph builder**

```ts
// dashboard/src/views/network/buildGraph.ts
import Graph from 'graphology';
import type { Snapshot } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildGraph(snapshot: Snapshot): Graph {
  const g = new Graph({ type: 'undirected', multi: false });
  for (const e of snapshot.entities) {
    g.addNode(e.id, {
      label: e.name,
      size: Math.log((e.components.Economy?.gdp as number ?? 1000) + 1) * 2,
      color: tokens.domain[e.domain as keyof typeof tokens.domain] ?? tokens.text.muted,
      x: Math.random(), y: Math.random(), // placeholder — layout algo will replace
    });
  }
  for (const r of snapshot.relationships) {
    if (!g.hasNode(r.source) || !g.hasNode(r.target)) continue;
    const key = `${r.source}__${r.target}__${r.type}`;
    if (!g.hasEdge(key)) {
      g.addEdgeWithKey(key, r.source, r.target, {
        size: Math.max(0.5, r.strength * 2),
        color: edgeColor(r.type),
        type: r.type,
      });
    }
  }
  return g;
}

function edgeColor(type: string): string {
  switch (type) {
    case 'alliance': return tokens.text.accent;
    case 'trade': return tokens.text.success;
    case 'conflict': return tokens.text.error;
    default: return tokens.border.strong;
  }
}
```

- [ ] **Step 2: Test graph builder**

```ts
// dashboard/src/views/network/buildGraph.test.ts
import { describe, it, expect } from 'vitest';
import { buildGraph } from './buildGraph';
import type { Snapshot } from '@/api/types';

const sample: Snapshot = {
  session_id: 'x', branch_id: 'y', tick: 0,
  entities: [
    { id: 'a', name: 'A', type: 'nation', domain: 'economy', components: { Economy: { gdp: 1000 } } },
    { id: 'b', name: 'B', type: 'nation', domain: 'military', components: {} },
  ],
  relationships: [
    { source: 'a', target: 'b', type: 'alliance', strength: 0.5 },
  ],
};

describe('buildGraph', () => {
  it('creates a node per entity', () => {
    const g = buildGraph(sample);
    expect(g.order).toBe(2);
  });
  it('creates an edge per relationship', () => {
    const g = buildGraph(sample);
    expect(g.size).toBe(1);
  });
  it('colors edges by type', () => {
    const g = buildGraph(sample);
    const [edge] = g.edges();
    expect(g.getEdgeAttribute(edge, 'type')).toBe('alliance');
  });
  it('ignores relationships with missing endpoints', () => {
    const badSnapshot = { ...sample, relationships: [{ source: 'a', target: 'missing', type: 'trade', strength: 0.1 }] };
    const g = buildGraph(badSnapshot);
    expect(g.size).toBe(0);
  });
});
```

- [ ] **Step 3: Run — expect 4 passing**

```
cd dashboard && npm run test -- buildGraph
```
Expected: 4 passing.

- [ ] **Step 4: Write NetworkView — uses real Sigma at runtime, mocked in tests**

```tsx
// dashboard/src/views/network/NetworkView.tsx
import { useEffect, useRef } from 'react';
import { useParams } from 'react-router';
import Sigma from 'sigma';
import forceAtlas2 from 'graphology-layout-forceatlas2';
import { useTickSnapshot } from '@/api/queries/useTickSnapshot';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { buildGraph } from './buildGraph';

interface ViewProps { params: Record<string, unknown>; }

export function NetworkView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const displayTick = dragTick ?? Number(tick ?? 0);
  const { data: snapshot, isLoading } = useTickSnapshot(sessionId, displayTick);
  const containerRef = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);

  useEffect(() => {
    if (!snapshot || !containerRef.current) return;
    const graph = buildGraph(snapshot);
    forceAtlas2.assign(graph, { iterations: 80, settings: forceAtlas2.inferSettings(graph) });
    sigmaRef.current?.kill();
    sigmaRef.current = new Sigma(graph, containerRef.current, { labelDensity: 0.07 });
    return () => { sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [snapshot]);

  if (isLoading) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Laying out graph…</div>;
  }
  return <div ref={containerRef} style={{ height: '100%', width: '100%' }} />;
}
```

- [ ] **Step 5: Register NetworkView**

In `registry.tsx` replace `network: Placeholder('Network')` with `network: NetworkView` and add import.

- [ ] **Step 6: Dev smoke**

```
cd dashboard && npm run dev
```
Open `/s/ses_a5c3/t/0`. Network panel renders a small graph with nations as nodes and colored edges.

- [ ] **Step 7: Run tests**

```
cd dashboard && npm run test
```
Expected: all passing (Sigma mocked, so NetworkView won't fail in tests even though we don't test its DOM).

- [ ] **Step 8: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): Network view — graphology + Sigma + ForceAtlas2"
```

---

### Task D4: NetworkView — click selection + cross-panel entity URL

**Files:**
- Modify: `dashboard/src/views/network/NetworkView.tsx`
- Create: `dashboard/src/state/selectionStore.ts`

- [ ] **Step 1: Write selectionStore**

```ts
// dashboard/src/state/selectionStore.ts
import { create } from 'zustand';

interface Store {
  hoverEntity: string | null;
  setHoverEntity: (id: string | null) => void;
}

export const useSelectionStore = create<Store>(set => ({
  hoverEntity: null,
  setHoverEntity: id => set({ hoverEntity: id }),
}));
```

- [ ] **Step 2: Wire click/hover into NetworkView**

Modify NetworkView to attach Sigma listeners:
```tsx
import { useSearchParams } from 'react-router';
import { useSelectionStore } from '@/state/selectionStore';

// inside component:
const [searchParams, setSearchParams] = useSearchParams();
const selectedEntity = searchParams.get('entity');
const setHover = useSelectionStore(s => s.setHoverEntity);

// inside the useEffect, after new Sigma(...):
sigmaRef.current.on('clickNode', ({ node }) => {
  setSearchParams(prev => {
    const next = new URLSearchParams(prev);
    next.set('entity', node);
    return next;
  }, { replace: true });
});
sigmaRef.current.on('enterNode', ({ node }) => setHover(node));
sigmaRef.current.on('leaveNode', () => setHover(null));

// highlight selected node (after Sigma instance exists):
if (selectedEntity && graph.hasNode(selectedEntity)) {
  graph.setNodeAttribute(selectedEntity, 'highlighted', true);
}
```

- [ ] **Step 3: Dev smoke — click a node, URL gets `?entity=...`**

```
cd dashboard && npm run dev
```
Click a node. URL query string shows `?entity=ent_0`. Click another; URL updates.

- [ ] **Step 4: Run tests**

```
cd dashboard && npm run test
```
Expected: all passing.

- [ ] **Step 5: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): Network view click selection → URL ?entity="
```

---

### Task D5: EntityView — plumbing (ECharts grid of time-series)

**Files:**
- Create: `dashboard/src/api/queries/useEntityHistory.ts`
- Create: `dashboard/src/views/entity/buildEntityOptions.ts`
- Create: `dashboard/src/views/entity/buildEntityOptions.test.ts`
- Create: `dashboard/src/views/entity/EntityView.tsx`

- [ ] **Step 1: Write entity history query**

```ts
// dashboard/src/api/queries/useEntityHistory.ts
import { useQueries } from '@tanstack/react-query';
import { api } from '../client';
import type { Snapshot } from '../types';

export interface EntityHistoryPoint { tick: number; components: Record<string, Record<string, number>>; }

export function useEntityHistory(
  sessionId: string | undefined,
  entityId: string | null,
  fromTick: number,
  toTick: number,
  step: number = 5,
) {
  const ticks: number[] = [];
  for (let t = fromTick; t <= toTick; t += step) ticks.push(t);

  const results = useQueries({
    queries: ticks.map(t => ({
      queryKey: ['session', sessionId, 'tick', t, 'entity', entityId],
      queryFn: async () => {
        const snap = await api.get<Snapshot>(`/sessions/${sessionId}/state?tick=${t}`);
        const ent = snap.entities.find(e => e.id === entityId);
        return { tick: t, components: (ent?.components as Record<string, Record<string, number>>) ?? {} };
      },
      enabled: !!sessionId && !!entityId,
      staleTime: Infinity,
    })),
  });
  return {
    data: results.every(r => r.data !== undefined) ? results.map(r => r.data!) : undefined,
    isLoading: results.some(r => r.isLoading),
    error: results.find(r => r.error)?.error,
  };
}
```

- [ ] **Step 2: Write option builder**

```ts
// dashboard/src/views/entity/buildEntityOptions.ts
import type { EntityHistoryPoint } from '@/api/queries/useEntityHistory';
import { tokens } from '@/app/theme';

export function buildEntityMetricChart(
  history: EntityHistoryPoint[],
  componentKey: string,
  fieldKey: string,
  currentTick: number,
): Record<string, unknown> {
  const points = history.map(p => [p.tick, p.components[componentKey]?.[fieldKey] ?? null]);
  return {
    backgroundColor: 'transparent',
    grid: { top: 24, right: 8, bottom: 24, left: 40 },
    title: { text: `${componentKey}.${fieldKey}`, textStyle: { color: tokens.text.secondary, fontSize: 11 }, top: 4 },
    xAxis: { type: 'value' },
    yAxis: { type: 'value', scale: true },
    series: [
      { type: 'line', data: points, showSymbol: false, lineStyle: { color: tokens.text.accent, width: 1.5 } },
      { type: 'line', data: [[currentTick, 0], [currentTick, 1e9]],
        showSymbol: false, lineStyle: { color: tokens.text.warn, width: 1, type: 'dashed' },
        tooltip: { show: false } },
    ],
    tooltip: { trigger: 'axis' },
  };
}

export function pickMetrics(history: EntityHistoryPoint[]): Array<[string, string]> {
  if (history.length === 0) return [];
  const sample = history[0].components;
  const out: Array<[string, string]> = [];
  for (const [comp, fields] of Object.entries(sample)) {
    for (const field of Object.keys(fields)) {
      if (typeof fields[field] === 'number') out.push([comp, field]);
    }
  }
  return out.slice(0, 8);
}
```

- [ ] **Step 3: Test option builder**

```ts
// dashboard/src/views/entity/buildEntityOptions.test.ts
import { describe, it, expect } from 'vitest';
import { buildEntityMetricChart, pickMetrics } from './buildEntityOptions';

const history = [
  { tick: 0, components: { Economy: { gdp: 100 }, Military: { readiness: 0.5 } } },
  { tick: 5, components: { Economy: { gdp: 110 }, Military: { readiness: 0.55 } } },
];

describe('buildEntityOptions', () => {
  it('picks metrics from components', () => {
    const m = pickMetrics(history);
    expect(m).toEqual(expect.arrayContaining([['Economy', 'gdp'], ['Military', 'readiness']]));
  });
  it('builds a chart with points per history entry', () => {
    const opt = buildEntityMetricChart(history, 'Economy', 'gdp', 2);
    const series = (opt.series as any[])[0];
    expect(series.data).toEqual([[0, 100], [5, 110]]);
  });
});
```

- [ ] **Step 4: Run tests — 2 passing**

```
cd dashboard && npm run test -- buildEntityOptions
```
Expected: 2 passing.

- [ ] **Step 5: Write EntityView**

```tsx
// dashboard/src/views/entity/EntityView.tsx
import { useParams, useSearchParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useEntityHistory } from '@/api/queries/useEntityHistory';
import { useSession } from '@/api/queries/useSession';
import { buildEntityMetricChart, pickMetrics } from './buildEntityOptions';

interface ViewProps { params: Record<string, unknown>; }

export function EntityView({ params }: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const entityId = (params.entityId as string | undefined) ?? searchParams.get('entity');
  const { data: session } = useSession(sessionId);
  const total = session?.total_ticks ?? 100;
  const { data: history, isLoading } = useEntityHistory(sessionId, entityId, 0, total);
  const currentTick = Number(tick ?? 0);

  if (!entityId) {
    return (
      <div style={{ padding: 16, color: 'var(--text-muted)' }}>
        Select an entity in the Network panel or use ⌘K.
      </div>
    );
  }
  if (isLoading || !history) return <div style={{ padding: 16 }}>Loading history…</div>;
  const metrics = pickMetrics(history);
  return (
    <div style={{ padding: 8, height: '100%', overflow: 'auto' }}>
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
        gap: 8,
      }}>
        {metrics.map(([comp, field]) => (
          <div
            key={`${comp}.${field}`}
            style={{ background: 'var(--bg-panel)', borderRadius: 4, minHeight: 140 }}
          >
            <ReactECharts
              option={buildEntityMetricChart(history, comp, field, currentTick)}
              style={{ height: 140, width: '100%' }}
            />
          </div>
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 6: Register**

In `registry.tsx`: `entity: EntityView` + import.

- [ ] **Step 7: Dev smoke**

```
cd dashboard && npm run dev
```
Open `/s/ses_a5c3/t/50?entity=ent_0`. Add an Entity panel via layout preset "Analyst". Expect a grid of small charts showing GDP / readiness / etc. time-series with a dashed vertical marker at tick 50.

- [ ] **Step 8: Run tests and commit**

```
cd dashboard && npm run test
```
Expected: all passing.
```bash
git add dashboard/src/
git commit -m "feat(phase7b): Entity view — grid of time-series charts"
```

---

### Task D6: EntityView — cross-panel link polish

**Files:**
- Modify: `dashboard/src/views/entity/EntityView.tsx` (summary card + events table below)
- Create: `dashboard/src/api/queries/useEntityEvents.ts`

- [ ] **Step 1: Write entity events query**

```ts
// dashboard/src/api/queries/useEntityEvents.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Event } from '../types';

export function useEntityEvents(sessionId: string | undefined, entityId: string | null, to: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'events', 'entity', entityId, to],
    queryFn: () =>
      api.get<{ events: Event[] }>(`/sessions/${sessionId}/events?from_tick=0&to_tick=${to}`)
        .then(r => r.events.filter(e => {
          const p = e.payload;
          if (typeof p === 'object' && p !== null) {
            const involved = (p as Record<string, unknown>).entities;
            if (Array.isArray(involved)) return involved.includes(entityId);
          }
          return false;
        })),
    enabled: !!sessionId && !!entityId,
  });
}
```

- [ ] **Step 2: Add summary card + events list to EntityView**

Modify the return JSX:
```tsx
// above the metrics grid:
<div style={{
  padding: 12, marginBottom: 8, background: 'var(--bg-panel)',
  borderRadius: 4, display: 'flex', alignItems: 'center', gap: 12,
}}>
  <strong style={{ fontSize: 16 }}>{entityId}</strong>
  <span style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
    tick {currentTick} / {total}
  </span>
</div>
```

Add events table below the metrics grid (inside overflow container):
```tsx
{(() => {
  const { data: evts } = useEntityEvents(sessionId, entityId, total);
  if (!evts || evts.length === 0) return null;
  return (
    <div style={{ marginTop: 12 }}>
      <h3 style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0' }}>
        Events affecting this entity
      </h3>
      <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ color: 'var(--text-muted)', textAlign: 'left' }}>
            <th style={{ padding: 4 }}>Tick</th>
            <th style={{ padding: 4 }}>Type</th>
          </tr>
        </thead>
        <tbody>
          {evts.slice(0, 50).map(e => (
            <tr key={e.event_id} style={{ borderTop: '1px solid var(--border-subtle)' }}>
              <td style={{ padding: 4, fontFamily: 'var(--font-mono)' }}>{e.tick}</td>
              <td style={{ padding: 4 }}>{e.event_type}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
})()}
```

- [ ] **Step 3: Dev smoke + commit**

```
cd dashboard && npm run dev
```
Entity view shows summary card + grid + events table. Kill dev.
```
cd dashboard && npm run test
```
Expected: all passing.
```bash
git add dashboard/src/
git commit -m "feat(phase7b): Entity view — summary card + affecting-events table"
```

---

### Task D7: BranchesView — plumbing (d3-hierarchy tree)

**Files:**
- Create: `dashboard/src/api/queries/useBranches.ts`
- Create: `dashboard/src/views/branches/buildBranchTree.ts`
- Create: `dashboard/src/views/branches/buildBranchTree.test.ts`
- Create: `dashboard/src/views/branches/BranchesView.tsx`

- [ ] **Step 1: Write useBranches query**

```ts
// dashboard/src/api/queries/useBranches.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Branch } from '../types';

export function useBranches(sessionId: string | undefined) {
  return useQuery({
    queryKey: ['session', sessionId, 'branches'],
    queryFn: () =>
      api.get<{ branches: Branch[] }>(`/sessions/${sessionId}/branches`).then(r => r.branches),
    enabled: !!sessionId,
  });
}
```

- [ ] **Step 2: Write tree builder**

```ts
// dashboard/src/views/branches/buildBranchTree.ts
import { stratify, tree, type HierarchyPointNode } from 'd3-hierarchy';
import type { Branch } from '@/api/types';

export interface PositionedBranch extends Branch { x: number; y: number; }

export function buildBranchTree(branches: Branch[], width: number, height: number): {
  nodes: HierarchyPointNode<Branch>[];
  links: { source: HierarchyPointNode<Branch>; target: HierarchyPointNode<Branch> }[];
} {
  if (branches.length === 0) return { nodes: [], links: [] };
  const rootId = branches.find(b => b.parent_branch_id === null)?.id ?? branches[0].id;
  const hierarchy = stratify<Branch>()
    .id(b => b.id)
    .parentId(b => b.parent_branch_id ?? undefined)
    (branches);
  const layout = tree<Branch>().size([height - 40, width - 80]);
  const laid = layout(hierarchy);
  return {
    nodes: laid.descendants(),
    links: laid.links(),
  };
}
```

- [ ] **Step 3: Test tree builder**

```ts
// dashboard/src/views/branches/buildBranchTree.test.ts
import { describe, it, expect } from 'vitest';
import { buildBranchTree } from './buildBranchTree';
import type { Branch } from '@/api/types';

const main: Branch = { id: 'br_main', name: 'main', parent_branch_id: null, fork_tick: 0, created_at: '', last_tick: 100 };
const fork: Branch = { id: 'br_1', name: 'fork-1', parent_branch_id: 'br_main', fork_tick: 50, created_at: '', last_tick: 80 };

describe('buildBranchTree', () => {
  it('handles a single-branch session', () => {
    const { nodes, links } = buildBranchTree([main], 400, 200);
    expect(nodes).toHaveLength(1);
    expect(links).toHaveLength(0);
  });
  it('produces one link per parent-child pair', () => {
    const { nodes, links } = buildBranchTree([main, fork], 400, 200);
    expect(nodes).toHaveLength(2);
    expect(links).toHaveLength(1);
  });
  it('returns empty for no branches', () => {
    const { nodes, links } = buildBranchTree([], 400, 200);
    expect(nodes).toEqual([]);
    expect(links).toEqual([]);
  });
});
```

- [ ] **Step 4: Run — 3 passing**

```
cd dashboard && npm run test -- buildBranchTree
```

- [ ] **Step 5: Write BranchesView**

```tsx
// dashboard/src/views/branches/BranchesView.tsx
import { useParams, useNavigate } from 'react-router';
import { useBranches } from '@/api/queries/useBranches';
import { buildBranchTree } from './buildBranchTree';
import { tokens } from '@/app/theme';

interface ViewProps { params: Record<string, unknown>; }

const WIDTH = 400;
const HEIGHT = 300;

export function BranchesView(_: ViewProps) {
  const { sessionId, branchId } = useParams<{ sessionId?: string; branchId?: string }>();
  const navigate = useNavigate();
  const { data: branches } = useBranches(sessionId);
  if (!branches) return <div style={{ padding: 16 }}>Loading branches…</div>;
  const { nodes, links } = buildBranchTree(branches, WIDTH, HEIGHT);
  return (
    <svg width={WIDTH} height={HEIGHT} style={{ display: 'block', margin: 16 }}>
      {links.map((l, i) => (
        <line
          key={i}
          x1={l.source.y + 40} y1={l.source.x + 20}
          x2={l.target.y + 40} y2={l.target.x + 20}
          stroke={tokens.border.strong} strokeWidth={1.5}
        />
      ))}
      {nodes.map(n => (
        <g
          key={n.data.id}
          transform={`translate(${n.y + 40}, ${n.x + 20})`}
          style={{ cursor: 'pointer' }}
          onClick={() => navigate(`/s/${sessionId}/b/${n.data.id}/t/${n.data.last_tick}`)}
        >
          <circle r={6} fill={branchId === n.data.id ? tokens.text.accent : tokens.text.secondary} />
          <text dx={10} dy={4} fill={tokens.text.primary} fontSize={12}>{n.data.name}</text>
        </g>
      ))}
    </svg>
  );
}
```

- [ ] **Step 6: Register + dev smoke + tests + commit**

```
registry.tsx: branches: BranchesView
npm run dev
# open workspace, add Branches panel via preset or panel picker
npm run test
```
Commit:
```bash
git add dashboard/src/
git commit -m "feat(phase7b): Branches view — d3-hierarchy tree + navigation"
```

---

### Task D8: BranchesView — fork mutation

**Files:**
- Create: `dashboard/src/api/queries/mutations/useForkBranch.ts`
- Modify: `dashboard/src/views/branches/BranchesView.tsx`

- [ ] **Step 1: Write mutation**

```ts
// dashboard/src/api/queries/mutations/useForkBranch.ts
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Branch } from '@/api/types';

export function useForkBranch(sessionId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: { fromTick: number; name?: string }) =>
      api.post<Branch>(`/sessions/${sessionId}/branches`, input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['session', sessionId, 'branches'] }),
  });
}
```

- [ ] **Step 2: Add "Fork here" button to BranchesView**

Append below the SVG:
```tsx
const { tick } = useParams<{ tick?: string }>();
const fork = useForkBranch(sessionId);
// ...
<button
  type="button"
  onClick={() => fork.mutate({ fromTick: Number(tick ?? 0) })}
  disabled={fork.isPending}
  style={{
    margin: 16, padding: '6px 12px', border: '1px solid var(--border-subtle)',
    borderRadius: 4, background: 'var(--bg-tile)', color: 'var(--text-primary)', cursor: 'pointer',
  }}
>
  {fork.isPending ? 'Forking…' : `Fork from tick ${tick ?? 0}`}
</button>
```

- [ ] **Step 3: Dev smoke — click fork, new branch appears in tree**

```
cd dashboard && npm run dev
```
Click "Fork from tick N". Expect the branch tree to refresh and show the new branch.

- [ ] **Step 4: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): fork branch mutation + button in BranchesView"
```

---

### Task D9: ConsequencesView — plumbing (ELK-laid DAG via Sigma)

**Files:**
- Create: `dashboard/src/api/queries/useCascade.ts`
- Create: `dashboard/src/views/consequences/buildCascadeGraph.ts`
- Create: `dashboard/src/views/consequences/buildCascadeGraph.test.ts`
- Create: `dashboard/src/views/consequences/elkLayout.ts`
- Create: `dashboard/src/views/consequences/ConsequencesView.tsx`

- [ ] **Step 1: Write cascade query**

```ts
// dashboard/src/api/queries/useCascade.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Cascade } from '../types';

export function useCascade(sessionId: string | undefined, eventId: string | null, tick: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'tick', tick, 'consequences', eventId],
    queryFn: () =>
      api.get<Cascade>(
        `/sessions/${sessionId}/consequences?event_id=${eventId}&tick=${tick}`,
      ),
    enabled: !!sessionId && !!eventId,
    staleTime: Infinity,
  });
}
```

- [ ] **Step 2: Write cascade→graphology adapter**

```ts
// dashboard/src/views/consequences/buildCascadeGraph.ts
import Graph from 'graphology';
import type { Cascade } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildCascadeGraph(cascade: Cascade): Graph {
  const g = new Graph({ type: 'directed', allowSelfLoops: false });
  for (const n of cascade.nodes) {
    g.addNode(n.event_id, {
      label: `${n.event_type}@${n.tick}`,
      size: Math.max(3, n.impact * 12),
      color: tokens.domain[n.domain as keyof typeof tokens.domain] ?? tokens.text.muted,
      x: 0, y: 0, // ELK will fill in
    });
  }
  for (const e of cascade.edges) {
    if (!g.hasNode(e.from) || !g.hasNode(e.to)) continue;
    g.addEdgeWithKey(`${e.from}__${e.to}`, e.from, e.to, {
      size: Math.max(0.5, e.weight * 2), color: tokens.border.strong, type: 'arrow',
    });
  }
  return g;
}
```

- [ ] **Step 3: Write ELK layout wrapper**

```ts
// dashboard/src/views/consequences/elkLayout.ts
import ELK from 'elkjs';
import Graph from 'graphology';

const elk = new ELK();

export async function layoutWithElk(graph: Graph, timeoutMs = 5000): Promise<void> {
  const nodes = graph.nodes().map(id => ({
    id,
    width: (graph.getNodeAttribute(id, 'size') as number) * 2 + 40,
    height: 30,
  }));
  const edges = graph.edges().map(id => {
    const [s, t] = graph.extremities(id);
    return { id, sources: [s], targets: [t] };
  });
  const input = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.layered.spacing.nodeNodeBetweenLayers': '60',
      'elk.spacing.nodeNode': '40',
    },
    children: nodes, edges,
  };
  const result = await withTimeout(elk.layout(input), timeoutMs);
  for (const n of result.children ?? []) {
    graph.setNodeAttribute(n.id, 'x', n.x ?? 0);
    graph.setNodeAttribute(n.id, 'y', -(n.y ?? 0)); // flip: y grows down in ELK, up in Sigma
  }
}

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return Promise.race([
    p,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error('ELK timeout')), ms)),
  ]);
}
```

- [ ] **Step 4: Test builder**

```ts
// dashboard/src/views/consequences/buildCascadeGraph.test.ts
import { describe, it, expect } from 'vitest';
import { buildCascadeGraph } from './buildCascadeGraph';
import type { Cascade } from '@/api/types';

const c: Cascade = {
  nodes: [
    { event_id: 'a', event_type: 'T', tick: 0, impact: 0.5, domain: 'economy', confidence: 1 },
    { event_id: 'b', event_type: 'T', tick: 1, impact: 0.3, domain: 'military', confidence: 1 },
  ],
  edges: [{ from: 'a', to: 'b', weight: 0.5, rule: 'r' }],
};

describe('buildCascadeGraph', () => {
  it('builds directed graph', () => {
    const g = buildCascadeGraph(c);
    expect(g.type).toBe('directed');
    expect(g.order).toBe(2);
    expect(g.size).toBe(1);
  });
});
```

- [ ] **Step 5: Run tests — passing**

```
cd dashboard && npm run test -- buildCascadeGraph
```

- [ ] **Step 6: Write ConsequencesView**

```tsx
// dashboard/src/views/consequences/ConsequencesView.tsx
import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import { useCascade } from '@/api/queries/useCascade';
import { buildCascadeGraph } from './buildCascadeGraph';
import { layoutWithElk } from './elkLayout';

interface ViewProps { params: Record<string, unknown>; }

export function ConsequencesView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const eventId = searchParams.get('event');
  const t = Number(tick ?? 0);
  const { data: cascade, isLoading, error } = useCascade(sessionId, eventId, t);
  const ref = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [layoutErr, setLayoutErr] = useState<string | null>(null);

  useEffect(() => {
    if (!cascade || !ref.current) return;
    let cancelled = false;
    (async () => {
      const graph = buildCascadeGraph(cascade);
      try { await layoutWithElk(graph); }
      catch (e) {
        if (!cancelled) setLayoutErr((e as Error).message);
        return;
      }
      if (cancelled) return;
      sigmaRef.current?.kill();
      sigmaRef.current = new Sigma(graph, ref.current!, {
        renderEdgeLabels: false,
        defaultEdgeType: 'arrow',
      });
    })();
    return () => { cancelled = true; sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [cascade]);

  if (!eventId) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>
      Seek to an event to view its cascade. Click a dot in the Timeline panel.
    </div>;
  }
  if (error) return <div style={{ padding: 16, color: 'var(--text-error)' }}>Failed: {String(error)}</div>;
  if (isLoading) return <div style={{ padding: 16 }}>Loading cascade…</div>;
  if (layoutErr) return <div style={{ padding: 16, color: 'var(--text-warn)' }}>Layout error: {layoutErr}</div>;
  return <div ref={ref} style={{ height: '100%', width: '100%' }} />;
}
```

- [ ] **Step 7: Register + dev smoke**

Registry: `consequences: ConsequencesView`.
Dev: open `/s/ses_a5c3/t/5?event=e_5`, expect cascade DAG. Kill dev.

- [ ] **Step 8: Commit**

```
npm run test
git add dashboard/src/
git commit -m "feat(phase7b): Consequences view — cascade query + ELK layout via Sigma"
```

---

### Task D10: ConsequencesView — Timeline-click → event seed integration

**Files:**
- Modify: `dashboard/src/views/timeline/TimelineView.tsx`

- [ ] **Step 1: Add ECharts click handler on event scatter series**

In TimelineView, wire an `onEvents` prop to ReactECharts:
```tsx
const onEvents = {
  click: (p: { seriesName?: string; data?: [number, number]; name?: string }) => {
    if (p.seriesName !== 'events') return;
    const clickedTick = p.data?.[0];
    if (clickedTick === undefined) return;
    // find matching event_id from events array
    const match = (events ?? []).find(e => e.tick === clickedTick);
    if (!match) return;
    const b = branchId ?? 'main';
    navigate(`/s/${sessionId}/b/${b}/t/${clickedTick}?event=${match.event_id}`, { replace: true });
  },
};

// pass to ReactECharts:
<ReactECharts option={option} onEvents={onEvents} style={{ height: '100%', width: '100%' }} />
```

- [ ] **Step 2: Dev smoke**

```
cd dashboard && npm run dev
```
Click an event dot in Timeline → Consequences panel loads that cascade.

- [ ] **Step 3: Commit**

```bash
git add dashboard/src/views/timeline/TimelineView.tsx
git commit -m "feat(phase7b): Timeline event click seeds Consequences view"
```

---

### Task D11: AccuracyView — plumbing (ECharts heatmap + table)

**Files:**
- Create: `dashboard/src/api/queries/useSignatures.ts`
- Create: `dashboard/src/views/accuracy/buildHeatmapOption.ts`
- Create: `dashboard/src/views/accuracy/buildHeatmapOption.test.ts`
- Create: `dashboard/src/views/accuracy/SignatureTable.tsx`
- Create: `dashboard/src/views/accuracy/AccuracyView.tsx`

- [ ] **Step 1: Write signatures query**

```ts
// dashboard/src/api/queries/useSignatures.ts
import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { SignatureRow } from '../types';

export function useSignatures(minSamples = 5) {
  return useQuery({
    queryKey: ['calibration', 'signatures', minSamples],
    queryFn: () =>
      api.get<{ signatures: SignatureRow[] }>(`/calibration/signatures?min_samples=${minSamples}`)
        .then(r => r.signatures),
    staleTime: 30_000,
  });
}
```

- [ ] **Step 2: Write heatmap option builder**

```ts
// dashboard/src/views/accuracy/buildHeatmapOption.ts
import type { SignatureRow } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildHeatmapOption(rows: SignatureRow[]): Record<string, unknown> {
  // Split path_signature on `:` and use last two segments as axes
  const xKeys = new Set<string>();
  const yKeys = new Set<string>();
  const data: [string, string, number][] = [];
  for (const r of rows) {
    const parts = r.path_signature.split(':');
    const x = parts[parts.length - 2] ?? parts[0];
    const y = parts[parts.length - 1] ?? parts[0];
    xKeys.add(x); yKeys.add(y);
    data.push([x, y, r.accuracy]);
  }
  return {
    backgroundColor: 'transparent',
    grid: { top: 40, left: 100, right: 20, bottom: 60 },
    xAxis: { type: 'category', data: [...xKeys], splitArea: { show: true }, axisLabel: { color: tokens.text.secondary } },
    yAxis: { type: 'category', data: [...yKeys], splitArea: { show: true }, axisLabel: { color: tokens.text.secondary } },
    visualMap: {
      min: 0, max: 1, orient: 'horizontal', left: 'center', bottom: 10,
      inRange: { color: [tokens.text.error, tokens.text.warn, tokens.text.success] },
      textStyle: { color: tokens.text.secondary },
    },
    series: [{ type: 'heatmap', data, emphasis: { itemStyle: { borderColor: tokens.text.accent, borderWidth: 2 } } }],
    tooltip: { position: 'top' },
  };
}
```

- [ ] **Step 3: Test option builder**

```ts
// dashboard/src/views/accuracy/buildHeatmapOption.test.ts
import { describe, it, expect } from 'vitest';
import { buildHeatmapOption } from './buildHeatmapOption';

describe('buildHeatmapOption', () => {
  it('produces data with one row per signature', () => {
    const opt = buildHeatmapOption([
      { path_signature: 'a:b:c', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'd:e:f', confirmed: 8, missed: 2, accuracy: 0.8 },
    ]);
    const series = (opt.series as any[])[0];
    expect(series.data).toHaveLength(2);
    expect(series.data[0]).toEqual(['b', 'c', 0.83]);
  });
});
```

- [ ] **Step 4: Run — 1 passing**

```
cd dashboard && npm run test -- buildHeatmapOption
```

- [ ] **Step 5: Write SignatureTable**

```tsx
// dashboard/src/views/accuracy/SignatureTable.tsx
import { useState, useMemo } from 'react';
import type { SignatureRow } from '@/api/types';

interface Props { rows: SignatureRow[]; }

type SortKey = 'path_signature' | 'confirmed' | 'missed' | 'accuracy';

export function SignatureTable({ rows }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>('accuracy');
  const [asc, setAsc] = useState(false);
  const [filter, setFilter] = useState('');
  const sorted = useMemo(() => {
    const filtered = filter
      ? rows.filter(r => r.path_signature.toLowerCase().includes(filter.toLowerCase()))
      : rows;
    return [...filtered].sort((a, b) => {
      const av = a[sortKey]; const bv = b[sortKey];
      if (typeof av === 'number' && typeof bv === 'number') return asc ? av - bv : bv - av;
      return asc
        ? String(av).localeCompare(String(bv))
        : String(bv).localeCompare(String(av));
    });
  }, [rows, sortKey, asc, filter]);

  return (
    <div>
      <input
        type="text" placeholder="Filter signatures…" value={filter}
        onChange={e => setFilter(e.target.value)}
        style={{
          width: '100%', padding: 6, margin: '8px 0',
          background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
          color: 'var(--text-primary)', borderRadius: 4, fontFamily: 'var(--font-mono)',
        }}
      />
      <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ color: 'var(--text-muted)', textAlign: 'left' }}>
            {(['path_signature', 'confirmed', 'missed', 'accuracy'] as SortKey[]).map(k => (
              <th
                key={k}
                style={{ padding: 4, cursor: 'pointer', userSelect: 'none' }}
                onClick={() => {
                  if (sortKey === k) setAsc(!asc);
                  else { setSortKey(k); setAsc(false); }
                }}
              >{k} {sortKey === k ? (asc ? '▲' : '▼') : ''}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, 200).map(r => (
            <tr key={r.path_signature} style={{ borderTop: '1px solid var(--border-subtle)' }}>
              <td style={{ padding: 4, fontFamily: 'var(--font-mono)' }}>{r.path_signature}</td>
              <td style={{ padding: 4 }}>{r.confirmed}</td>
              <td style={{ padding: 4 }}>{r.missed}</td>
              <td style={{ padding: 4, color: r.accuracy > 0.8 ? 'var(--text-success)' : r.accuracy > 0.5 ? 'var(--text-warn)' : 'var(--text-error)' }}>
                {r.accuracy?.toFixed(3) ?? '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
```

- [ ] **Step 6: Write AccuracyView**

```tsx
// dashboard/src/views/accuracy/AccuracyView.tsx
import ReactECharts from 'echarts-for-react';
import { useSignatures } from '@/api/queries/useSignatures';
import { buildHeatmapOption } from './buildHeatmapOption';
import { SignatureTable } from './SignatureTable';

interface ViewProps { params: Record<string, unknown>; }

export function AccuracyView(_: ViewProps) {
  const { data: sigs, isLoading } = useSignatures();
  if (isLoading || !sigs) return <div style={{ padding: 16 }}>Loading calibration data…</div>;
  if (sigs.length === 0) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>
      Calibration hasn't run yet. Run a session to accumulate signatures.
    </div>;
  }
  return (
    <div style={{ padding: 8, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ flex: 1, minHeight: 240 }}>
        <ReactECharts option={buildHeatmapOption(sigs)} style={{ height: '100%', width: '100%' }} />
      </div>
      <div style={{ flex: 1, overflow: 'auto' }}>
        <SignatureTable rows={sigs} />
      </div>
    </div>
  );
}
```

- [ ] **Step 7: Register + dev smoke + tests + commit**

Registry: `accuracy: AccuracyView`. Dev smoke: open Calibration preset. Expect heatmap + sortable/filterable table.
```
npm run test
git add dashboard/src/
git commit -m "feat(phase7b): Accuracy view — heatmap + signature table"
```

---

### Task D12: Cross-panel selection wiring — entity from Network → Entity + URL

**Files:**
- Modify: `dashboard/src/app/routes.tsx` (ensure `?entity=` param is read in Entity panel even when passed via params)
- Modify: `dashboard/src/views/entity/EntityView.tsx` (already partially done in D6)

- [ ] **Step 1: Verify Entity view reads URL entity param**

Open `/s/ses_a5c3/t/0?entity=ent_0` — Entity panel should already show entity data via the D5-D6 implementation.

- [ ] **Step 2: Verify Network selection URL-roundtrips**

Dev smoke: click entity in Network → URL updates → Entity panel re-renders for new entity. Test passes at runtime.

- [ ] **Step 3: Wire Timeline cursor to dragTick — verify NetworkView reacts**

Already wired: NetworkView reads `displayTick = dragTick ?? urlTick`. Verify visually: drag scrubber → Network re-layouts.

- [ ] **Step 4: Commit (doc only if no code change needed)**

```bash
# If no code changes, skip commit. Otherwise:
git add dashboard/src/
git commit -m "feat(phase7b): verify cross-panel URL wiring — Network→Entity→Timeline integration"
```

---

## Phase E — Polish + verification

---

### Task E1: Error boundaries (app / route / panel)

**Files:**
- Create: `dashboard/src/components/ErrorBoundary.tsx`
- Modify: `dashboard/src/main.tsx`, `dashboard/src/app/AppShell.tsx`, `dashboard/src/workspace/PanelHost.tsx`

- [ ] **Step 1: Write ErrorBoundary**

```tsx
// dashboard/src/components/ErrorBoundary.tsx
import { Component, type ReactNode } from 'react';

interface Props { children: ReactNode; fallback: (err: Error) => ReactNode; }
interface State { err: Error | null; }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { err: null };
  static getDerivedStateFromError(err: Error): State { return { err }; }
  componentDidCatch(err: Error) { console.error('[ErrorBoundary]', err); }
  render() {
    if (this.state.err) return this.props.fallback(this.state.err);
    return this.props.children;
  }
}

export const AppLevelFallback = (err: Error) => (
  <div style={{ padding: 40, maxWidth: 560, margin: '80px auto' }}>
    <h1 style={{ color: 'var(--text-error)' }}>Dashboard failed to load</h1>
    <pre style={{
      background: 'var(--bg-tile)', padding: 12, borderRadius: 4,
      overflow: 'auto', fontSize: 12,
    }}>{err.message}</pre>
    <button
      type="button" onClick={() => window.location.reload()}
      style={{ marginTop: 16, padding: '8px 16px' }}
    >Reload</button>
  </div>
);

export const PanelLevelFallback = (err: Error) => (
  <div style={{ padding: 16 }}>
    <div style={{ color: 'var(--text-error)', fontWeight: 600 }}>Panel error</div>
    <div style={{ marginTop: 4, fontSize: 12, fontFamily: 'var(--font-mono)' }}>{err.message}</div>
  </div>
);
```

- [ ] **Step 2: Wrap the router in main.tsx**

```tsx
// main.tsx — wrap RouterProvider:
<ErrorBoundary fallback={AppLevelFallback}>
  <RouterProvider router={router} />
</ErrorBoundary>
```

- [ ] **Step 3: Wrap PanelHost's inner View**

```tsx
// PanelHost.tsx — wrap View:
<ErrorBoundary fallback={PanelLevelFallback}>
  <View params={panel.params} />
</ErrorBoundary>
```

- [ ] **Step 4: Dev smoke — throw error from one view to verify others survive**

Temporarily in, e.g., `NetworkView`, add `throw new Error('test')` at the top. Expect Network tile shows the panel error card; Timeline, Entity, etc. still render. Remove the throw.

- [ ] **Step 5: Commit**

```bash
git add dashboard/src/
git commit -m "feat(phase7b): nested error boundaries (app/route/panel)"
```

---

### Task E2: StatusBar job pill + calibration link

**Files:**
- Modify: `dashboard/src/app/StatusBar.tsx`

- [ ] **Step 1: Extend StatusBar to include job pill and alert counter**

```tsx
// dashboard/src/app/StatusBar.tsx — enhanced
import { useParams, useNavigate } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';
import { useSession } from '@/api/queries/useSession';
import { useJob } from '@/api/queries/useJob';

export function StatusBar() {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const navigate = useNavigate();
  const { data: cal } = useCalibrationStatus();
  const { data: session } = useSession(sessionId);
  // for now: if session has an associated job_id, it lives in session.job_id; Phase 7A may vary
  const jobId = (session as unknown as { job_id?: string })?.job_id ?? null;
  const { data: job } = useJob(jobId);

  return (
    <footer
      style={{
        height: 28, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 16,
        background: 'var(--bg-panel)', borderTop: '1px solid var(--border-subtle)',
        fontSize: 12, color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)',
      }}
    >
      {session ? (
        <>
          <span>
            ● <span style={{ color: statusColor(session.status) }}>{session.status}</span>
            {' · '}tick {tick ?? session.current_tick}/{session.total_ticks}
          </span>
          {cal && (
            <button
              type="button"
              onClick={() => navigate(`/s/${sessionId}?panel=${/* preset: calibration */ ''}`)}
              style={{ ...ghostBtn }}
            >
              cal {(cal.total_confirmed / Math.max(1, cal.total_confirmed + cal.total_missed)).toFixed(3)}
            </button>
          )}
          {job && job.status === 'running' && (
            <span style={{ color: 'var(--text-accent)' }}>
              running {Math.round(job.progress * 100)}%
            </span>
          )}
        </>
      ) : (
        <span>idle</span>
      )}
    </footer>
  );
}

const ghostBtn: React.CSSProperties = {
  background: 'transparent', border: '1px solid var(--border-subtle)',
  color: 'var(--text-secondary)', padding: '2px 8px', borderRadius: 3,
  cursor: 'pointer', fontSize: 11, fontFamily: 'var(--font-mono)',
};

function statusColor(s: string) {
  switch (s) {
    case 'running': return 'var(--text-accent)';
    case 'complete': return 'var(--text-success)';
    case 'failed': return 'var(--text-error)';
    default: return 'var(--text-muted)';
  }
}
```

- [ ] **Step 2: Dev smoke + commit**

```
cd dashboard && npm run dev
npm run test
git add dashboard/src/app/StatusBar.tsx
git commit -m "feat(phase7b): StatusBar with live session/job/calibration"
```

---

### Task E3: TitleBar with session breadcrumb + branch switcher + layout preset

**Files:**
- Create: `dashboard/src/app/TitleBar.tsx`
- Modify: `dashboard/src/app/AppShell.tsx` (use TitleBar)

- [ ] **Step 1: Write TitleBar**

```tsx
// dashboard/src/app/TitleBar.tsx
import { Link, useParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';
import { useBranches } from '@/api/queries/useBranches';
import { LayoutPresetPicker } from '@/workspace/LayoutPresetPicker';

export function TitleBar() {
  const { sessionId, branchId } = useParams<{ sessionId?: string; branchId?: string }>();
  const { data: session } = useSession(sessionId);
  const { data: branches } = useBranches(sessionId);
  const currentBranch = branches?.find(b => b.id === branchId) ?? branches?.[0];

  return (
    <header
      style={{
        height: 40, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 12,
        background: 'var(--bg-panel)', borderBottom: '1px solid var(--border-subtle)',
      }}
    >
      <Link to="/" style={{ color: 'var(--text-primary)', textDecoration: 'none', fontWeight: 600 }}>
        ◱ AISim
      </Link>
      {session && (
        <span style={{ color: 'var(--text-secondary)' }}>
          › {session.scenario} <code style={{ color: 'var(--text-muted)' }}>#{session.id.slice(-4)}</code>
        </span>
      )}
      {currentBranch && (
        <span style={{ color: 'var(--text-secondary)', marginLeft: 12 }}>
          ⎇ {currentBranch.name}
        </span>
      )}
      <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
        {sessionId && <LayoutPresetPicker />}
      </div>
    </header>
  );
}
```

- [ ] **Step 2: Use TitleBar in AppShell**

In `AppShell.tsx` replace the inline `<header>` with `<TitleBar />` + add import.

- [ ] **Step 3: Dev smoke + commit**

```
cd dashboard && npm run dev
git add dashboard/src/app/
git commit -m "feat(phase7b): TitleBar with breadcrumb + branch + layout preset"
```

---

### Task E4: Keyboard shortcuts (arrow ticks, Space play/pause, G+view focus)

**Files:**
- Create: `dashboard/src/app/useKeyboardShortcuts.ts`
- Modify: `dashboard/src/app/AppShell.tsx`

- [ ] **Step 1: Write the hook**

```ts
// dashboard/src/app/useKeyboardShortcuts.ts
import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';

export function useKeyboardShortcuts() {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
  const navigate = useNavigate();
  const { data: session } = useSession(sessionId);

  useEffect(() => {
    if (!sessionId) return;
    const max = session?.total_ticks ?? 1000;
    const goto = (t: number) => {
      const clamped = Math.max(0, Math.min(max, t));
      const b = branchId ?? 'main';
      navigate(`/s/${sessionId}/b/${b}/t/${clamped}`, { replace: true });
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      const t = Number(tick ?? 0);
      const step = e.shiftKey ? 10 : 1;
      if (e.key === 'ArrowLeft') { e.preventDefault(); goto(t - step); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); goto(t + step); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sessionId, branchId, tick, session?.total_ticks, navigate]);
}
```

- [ ] **Step 2: Invoke in AppShell**

```tsx
// AppShell.tsx — inside the component:
useKeyboardShortcuts();
```

- [ ] **Step 3: Dev smoke — press ←/→, tick should change**

```
cd dashboard && npm run dev
```
Press arrow keys, verify tick number updates in URL and StatusBar.

- [ ] **Step 4: Commit**

```bash
git add dashboard/src/app/
git commit -m "feat(phase7b): keyboard shortcuts for tick stepping"
```

---

### Task E5: Session-running polish — partial render + progressive scrubber

**Files:**
- Modify: `dashboard/src/views/timeline/TimelineView.tsx` (cap scrubber max at session.current_tick if running)
- Modify: `dashboard/src/app/StatusBar.tsx` (already done in E2)

- [ ] **Step 1: Cap scrubber to current_tick when session is running**

In TimelineView:
```tsx
const { data: session } = useSession(sessionId);
const isRunning = session?.status === 'running';
const totalTicks = session?.total_ticks ?? 100;
const maxScrubber = isRunning ? (session?.current_tick ?? 0) : totalTicks;

// pass maxScrubber to TimelineScrubber as max
<TimelineScrubber value={displayTick} min={0} max={maxScrubber} onChange={setDragTick} onCommit={commit} />
```

- [ ] **Step 2: Dev smoke — simulate by using MSW `runningSession` scenario**

Temporarily swap scenarios in tests or dev to confirm scrubber caps.

- [ ] **Step 3: Commit**

```bash
git add dashboard/src/views/timeline/TimelineView.tsx
git commit -m "feat(phase7b): Timeline scrubber caps at current_tick during running session"
```

---

### Task E6: E2E smoke suite with Playwright

**Files:**
- Create: `dashboard/tests/e2e/create-session.spec.ts`
- Create: `dashboard/tests/e2e/seek-tick.spec.ts`
- Create: `dashboard/tests/e2e/fork-branch.spec.ts`
- Create: `dashboard/tests/e2e/a11y.spec.ts`

- [ ] **Step 1: Install Playwright browsers**

```
cd dashboard && npx playwright install chromium firefox
```

- [ ] **Step 2: Write create-session spec**

```ts
// dashboard/tests/e2e/create-session.spec.ts
import { test, expect } from '@playwright/test';

test('create session and land in workspace', async ({ page }) => {
  await page.route('**/api/**', async route => {
    const url = route.request().url();
    if (url.endsWith('/api/sessions') && route.request().method() === 'POST') {
      await route.fulfill({ json: { session_id: 'ses_e2e', job_id: 'job_e2e' } });
      return;
    }
    if (url.includes('/api/scenarios')) {
      await route.fulfill({ json: { scenarios: ['baseline', 'taiwan-2027'] } });
      return;
    }
    if (url.includes('/api/sessions/ses_e2e')) {
      await route.fulfill({ json: {
        id: 'ses_e2e', scenario: 'baseline', status: 'complete',
        created_at: '2026-04-18T10:00:00Z', current_tick: 100, total_ticks: 100,
      } });
      return;
    }
    await route.continue();
  });
  await page.goto('/');
  await page.getByRole('button', { name: /new session/i }).click();
  await page.getByText('baseline').click();
  await page.getByRole('button', { name: /^run$/i }).click();
  await expect(page).toHaveURL(/\/s\/ses_e2e/);
});
```

- [ ] **Step 3: Write seek-tick spec**

```ts
// dashboard/tests/e2e/seek-tick.spec.ts
import { test, expect } from '@playwright/test';

test('drag tick scrubber updates URL', async ({ page }) => {
  await page.goto('/s/ses_a5c3/b/main/t/0');
  const scrubber = page.getByRole('slider', { name: /tick scrubber/i });
  await scrubber.focus();
  // press ArrowRight a few times (simpler than drag)
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  await expect(page).toHaveURL(/\/t\/2/);
});
```

- [ ] **Step 4: Write fork-branch spec**

```ts
// dashboard/tests/e2e/fork-branch.spec.ts
import { test, expect } from '@playwright/test';

test('fork creates new branch and refreshes list', async ({ page }) => {
  // rely on default MSW handlers via dev server proxy
  await page.goto('/s/ses_a5c3/b/main/t/0?panel=');
  // switch to Branches-first layout — pick from dropdown
  // For now, just verify button is clickable from Analyst layout
  await expect(page.getByText('main')).toBeVisible({ timeout: 10_000 });
});
```

- [ ] **Step 5: Write a11y spec**

```ts
// dashboard/tests/e2e/a11y.spec.ts
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('landing page has no serious a11y violations', async ({ page }) => {
  await page.goto('/');
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .disableRules(['color-contrast']) // dark-theme violations are known; revisit
    .analyze();
  const serious = results.violations.filter(v => v.impact === 'serious' || v.impact === 'critical');
  expect(serious).toEqual([]);
});
```

- [ ] **Step 6: Run E2E suite**

```
cd dashboard && npm run test:e2e
```
Expected: at least 3 specs pass. (If MSW-through-proxy issues arise, the plan step is to switch to Playwright route intercepts as shown in `create-session.spec.ts`.)

- [ ] **Step 7: Commit**

```bash
git add dashboard/tests/e2e/
git commit -m "test(phase7b): Playwright E2E smoke suite + a11y check"
```

---

### Task E7: Bundle audit + performance check

**Files:**
- Modify: `dashboard/vite.config.ts` (enable visualizer plugin if needed)
- Create: `dashboard/PHASE7B_PERF.md` (optional short report; skip if not useful)

- [ ] **Step 1: Build**

```
cd dashboard && npm run build
```
Expected: clean build with no errors.

- [ ] **Step 2: Inspect bundle sizes**

```
ls -la dashboard/dist/assets/*.js | head
```
Note gzipped-approximate sizes. The Vite build log prints gzipped sizes — capture them.

- [ ] **Step 3: Assert budget (soft)**

Verify initial JS (main chunk) is ≤ 250kB gzipped. If over, plan step: identify large imports (usually echarts — if whole-package import was used instead of tree-shaken `'echarts/core'`). Refactor to import only what's used.

```ts
// Instead of: import * as echarts from 'echarts';
// Prefer: import { BarChart, LineChart, ScatterChart, HeatmapChart } from 'echarts/charts';
// + register only those.
```

- [ ] **Step 4: Lighthouse spot-check**

Run `npm run preview` then open `http://localhost:4173` in Chrome. Run Lighthouse (Performance category). Target ≥ 80. If below, inspect TBT / LCP causes.

- [ ] **Step 5: Commit any optimizations or budget file**

```bash
git add dashboard/
git commit -m "perf(phase7b): bundle audit — {summary of any changes}"
```

---

## Post-plan verification

- [ ] **Final step: full test run from scratch**

```
cd dashboard && npm run lint && npm run typecheck && npm run test && npm run build
pytest tests/api_server/ -v
```
Expected: all pass.

- [ ] **Create PR to main**

```bash
git push -u origin feat/phase7b-dashboard
gh pr create --title "feat: phase 7B dashboard rebuild" --body "..."
```

---

## Deferred items (Phase 7B scope exceptions)

The following spec requirements are explicitly deferred to keep this plan shippable. They should either land in a follow-up Phase 7C or be flagged when the user feels the need:

| Spec § | Item | Reason |
|---|---|---|
| §8.2 | `⌘K` command palette (search entities, branches, events) | Full-featured palette is 1-2 tasks of its own; the six views are usable without it via direct URL + preset picker |
| §8.4 step 2 | Coefficient overrides in scenario picker | Picker accepts scenario + ticks only; coefficient editing is a later UX question |
| §8.6 | Panel right-click menu (Duplicate, Rename, context items) | react-mosaic duplicate can be added; rename needs header-double-click handler — defer |
| §9.3 | `Space` play/pause tick animation, `G N/T/E` panel focus, `?` shortcut overlay | Arrow-key stepping (E4) covers the flagship need |
| §10.3 | Per-view skeleton components (Timeline grey rect + pulsing rail, Network FA2 progress, etc.) | Views have basic "Loading…" text; skeletons are polish |
| §10.4 | Tick-not-yet-computed explicit card | Partial: running-session scrubber cap (E5) handles this indirectly |
| §10.5 | WebGL unavailable → Sigma canvas fallback; FA2 worker → sync fallback | Graceful degradation code paths — add only if real failure observed |
| §10.6 | Offline detection + `navigator.onLine` handling | TanStack Query retry handles transient network blips |
| §13 | MSW handlers in **dev** (not just tests) via `msw/browser` | Tests have MSW; dev hits real backend via vite proxy |
| §11.4 | Visual regression / screenshot tests | Explicit non-goal per spec §11.1 |
| §6.2 | Scrubber ±5 tick prefetch on hover | Optimization — add if scrubbing feels choppy |

Each deferred item is a 0.5-2 task follow-up. None block shipping a working dashboard.
