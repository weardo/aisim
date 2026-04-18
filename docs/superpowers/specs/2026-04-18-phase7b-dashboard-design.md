# Phase 7B — Dashboard Design

**Date:** 2026-04-18
**Status:** Approved, ready for implementation planning
**Supersedes:** the current `dashboard/` implementation (to be rebuilt in place)
**Depends on:** Phase 7A REST API (`aisim/api_server/`), landed 2026-04-18

## 1. Goal

Rebuild `dashboard/` as an analyst-grade power-tool for exploring AISim runs. Six interactive views — Timeline, Network, Consequences, Branches, Entity, Accuracy — in a docked multi-panel workspace, sharing selection and tick state across panels, with URL-as-source-of-truth for shareable deep links.

The existing `dashboard/` (React 19 + Vite + recharts + axios) is deleted and rebuilt in place on top of a new stack chosen for analyst-scale data density and professional UX conventions.

## 2. Non-goals

- No editing of simulation state from the UI. Runs come from scenarios committed to YAML; writes happen through existing REST mutations (create session, fork branch) — never by mutating a chart.
- No collaborative multi-cursor / realtime presence. Single-user tool; URLs are the sharing primitive.
- No mobile / narrow-viewport support. Below ~1024px viewport, show "Workspace requires desktop" card.
- No internationalization. English only.
- No visual regression testing infrastructure this phase.
- No SSE / WebSocket streaming. Polling intervals are sufficient and Phase 7A doesn't expose streaming.

## 3. Architectural decisions

### 3.1 Container shape — docked multi-panel workspace
Multiple views visible simultaneously, resizable and rearrangeable tiles (DevTools / Blender / DAW aesthetic). Analysts compare network + entity + timeline at the same time without tab switching.

### 3.2 Dock library — `react-mosaic-component`
Palantir-origin, mature, ~15kB gzipped, excellent TypeScript support. Mosaic tiles are keyed by string IDs; the recursive `MosaicNode<PanelId>` tree becomes the URL-serializable layout.

### 3.3 Aesthetic — dark "power-tool"
Linear / Arc / Chrome DevTools palette: near-black background, muted indigo/teal accents, dense layouts, monospace for numeric data. Blueprint dark theme is the starting point (react-mosaic is Blueprint-styled), overridden with a custom CSS variable palette in `src/app/theme.ts`.

### 3.4 Visualization stack
| Purpose | Library | Why |
|---|---|---|
| Network graph renderer | `sigma` v3 + `graphology` | WebGL, scales to 10k+ nodes, force-directed layouts |
| Force layout | `graphology-layout-forceatlas2` (worker variant) | Gephi's ForceAtlas2 algorithm, incremental warm-start |
| DAG layout | `elkjs` | Eclipse Layout Kernel; layered/orthogonal routing; superior to dagre |
| DAG renderer | `sigma` (same as network, different layout input) | One rendering pipeline, consistent interactions |
| Chart library | Apache ECharts (`echarts` + `echarts-for-react`) | Enterprise-grade; heatmap, sankey, dataZoom, timeline |
| Tree layout (branches) | `d3-hierarchy` + React SVG | ~20-node tree, no need for full graph lib |
| Data tables | `@tanstack/react-table` | Virtualization for 500+ row tables |

Recharts is removed entirely.

### 3.5 Data + state — TanStack Query + Zustand
- **TanStack Query (v5)** for all server state: session snapshots, tick fetches, branch lists, job polling, metadata. Cache keyed on URL-derived parameters (see §6).
- **Zustand** for ephemeral client state: drag-in-flight tick value, hover, modal open/closed, form drafts. No server data in Zustand.

### 3.6 Routing — React Router v7, URL as source of truth
URL holds everything shareable: session, branch, tick, selected entity, panel layout. Zustand holds only what shouldn't survive a refresh.

```
/                                         — landing (session picker)
/s/:sessionId                             — session loaded, default layout
/s/:sessionId/b/:branchId                 — specific branch
/s/:sessionId/b/:branchId/t/:tick         — specific tick
  ?entity=<eid>                           — selected entity (cross-panel)
  ?panel=<base64url(JSON(WorkspaceState))> — full workspace layout
```

### 3.7 Dashboard migration — rebuild in place
Delete `dashboard/src/*` entirely, keep `package.json` and `vite.config.ts` as skeletons (upgraded). Scaffold new structure (§5). No parallel `dashboard-v2/` directory, no co-existing recharts/ECharts.

## 4. Panel abstraction (hard-to-change)

```ts
type ViewKind = 'timeline' | 'network' | 'consequences' | 'branches' | 'entity' | 'accuracy';
type PanelId = string;                       // unique per tile instance: 'entity-1', 'entity-2'
type Panel = { kind: ViewKind; params: Record<string, unknown> };
type Layout = MosaicNode<PanelId> | null;    // react-mosaic's recursive binary tree
type WorkspaceState = { layout: Layout; panels: Record<PanelId, Panel> };
```

**Invariants:**
- Panels are `{kind, params}` tuples, not singleton views — two Entity panels side-by-side is a supported first-class case.
- Views are pure functions of `(routeParams, panel.params)`. No view-local global state like "the selected entity" — that's a route param.
- `WorkspaceState` is serialized to the `?panel=` query string as `base64url(JSON(state))` for shareable links.

## 5. File structure

```
dashboard/
├── index.html
├── package.json
├── vite.config.ts
├── tsconfig.json
├── tests/
│   ├── e2e/                              (Playwright)
│   │   ├── create-session.spec.ts
│   │   ├── seek-tick.spec.ts
│   │   ├── fork-branch.spec.ts
│   │   └── a11y.spec.ts
│   ├── msw/
│   │   ├── handlers.ts                   (default happy-path)
│   │   └── scenarios.ts                  (running, failed, empty, dense, apiDown)
│   └── setup.ts                          (vitest global setup)
└── src/
    ├── main.tsx                          (bootstrap, providers)
    ├── app/
    │   ├── AppShell.tsx                  (title bar + status bar + workspace host)
    │   ├── TitleBar.tsx
    │   ├── StatusBar.tsx
    │   ├── routes.tsx                    (React Router v7 config)
    │   └── theme.ts                      (dark-tool CSS variables, Blueprint overrides)
    ├── workspace/
    │   ├── Workspace.tsx                 (mosaic host)
    │   ├── PanelHost.tsx                 (tile wrapper, view dispatch, error boundary)
    │   ├── LayoutSerializer.ts           (Layout <-> base64url URL param, roundtrip tested)
    │   └── defaultLayouts.ts             (Overview, Analyst, Calibration, Empty presets)
    ├── views/
    │   ├── timeline/
    │   │   ├── TimelineView.tsx
    │   │   ├── buildTimelineOption.ts    (pure ECharts option builder, unit tested)
    │   │   └── TimelineScrubber.tsx      (drag/drop logic)
    │   ├── network/
    │   │   ├── NetworkView.tsx
    │   │   ├── buildGraph.ts             (snapshot -> graphology Graph, unit tested)
    │   │   └── forceAtlasWorker.ts       (Web Worker for layout)
    │   ├── consequences/
    │   │   ├── ConsequencesView.tsx
    │   │   ├── buildCascadeGraph.ts      (pure, unit tested)
    │   │   └── elkLayout.ts              (elkjs wrapper with timeout + dagre fallback)
    │   ├── branches/
    │   │   ├── BranchesView.tsx
    │   │   └── buildBranchTree.ts        (d3-hierarchy adapter, unit tested)
    │   ├── entity/
    │   │   ├── EntityView.tsx
    │   │   └── buildEntityOptions.ts     (grid of ECharts options, unit tested)
    │   └── accuracy/
    │       ├── AccuracyView.tsx
    │       ├── buildHeatmapOption.ts     (unit tested)
    │       └── SignatureTable.tsx
    ├── api/
    │   ├── client.ts                     (fetch wrapper, base URL from env)
    │   ├── types.ts                      (REST response types mirroring Phase 7A)
    │   └── queries/
    │       ├── useSession.ts
    │       ├── useTickSnapshot.ts
    │       ├── useBranches.ts
    │       ├── useJob.ts                 (interval polling)
    │       ├── useCalibration.ts
    │       ├── useScenarios.ts
    │       ├── useNations.ts
    │       ├── useCoefficients.ts
    │       └── mutations/
    │           ├── useCreateSession.ts
    │           ├── useForkBranch.ts
    │           └── useCancelJob.ts
    ├── state/
    │   ├── workspaceStore.ts             (layout, panels, drag-in-flight tick, UI prefs)
    │   └── selectionStore.ts             (hover, transient selection not in URL)
    ├── lib/
    │   ├── graph/                        (Sigma + graphology helpers: renderer config, common tooltips)
    │   ├── dag/                          (ELK wrapper, layered config, dagre fallback)
    │   └── charts/                       (ECharts theme, palettes, shared option fragments)
    └── components/                       (shared UI: Button, Dropdown, CommandPalette, Modal, Toast)
```

## 6. Data flow

### 6.1 Query key convention
```ts
['session', sessionId]                                 // metadata
['session', sessionId, 'branches']                     // branch list
['session', sessionId, 'tick', tick]                   // full snapshot
['session', sessionId, 'tick', tick, 'network']        // graph projection
['session', sessionId, 'tick', tick, 'consequences']   // cascade DAG
['session', sessionId, 'tick', tick, 'entity', eid]    // single-entity history
['job', jobId]                                         // polled while running
['scenarios']                                          // static metadata
['nations']
['coefficients']
['calibration']                                        // status + path signatures
```
Prefix-based invalidation: forking a branch invalidates `['session', sessionId, 'branches']`; starting a new run invalidates `['session', sessionId]` subtree.

### 6.2 Tick scrubber (flagship interaction)
- During drag: Zustand `dragTick` updates every frame; URL is not touched.
- Display value: `dragTick ?? urlTick` — all panels key their queries on this.
- Cache behavior: `staleTime: Infinity` on tick-keyed queries (snapshots are immutable); repeat ticks are cache hits.
- Prefetch ±5 ticks on scrubber hover for buttery dragging.
- On drop: `navigate('/s/X/b/Y/t/' + dragTick)` commits; Zustand `dragTick` cleared.
- `placeholderData: keepPreviousData` prevents skeleton flash; previous tick's data renders at 90% opacity until new data arrives.

### 6.3 Polling intervals
- Job status: 1s while `running`, false otherwise.
- Calibration status: 5s while any job running, else static.
- All other queries: no polling; fetch on mount, refetch on window focus (TanStack default).

### 6.4 Mutations
- `useCreateSession` — POST `/api/sessions`; on success, seed cache with session, navigate to `/s/{id}/t/0`.
- `useForkBranch` — POST `/api/sessions/{id}/branches`; on success, invalidate `['session', sessionId, 'branches']`.
- `useCancelJob` — POST `/api/jobs/{id}/cancel`; on success, invalidate `['job', jobId]`.
- No optimistic updates for these (server-authoritative, rare). Optimistic only for cosmetic state (tag color, pin).

## 7. Views

### 7.1 TimelineView
- **Library:** Apache ECharts with `dataZoom` (inside + slider), `timeline` component, mixed `line` + `scatter` series.
- **Data:** range query over ticks; event stream from `/api/sessions/{id}/events?range=...`.
- **Layout:** top band — 1-3 pinned global metrics (line); middle band — event swimlane (scatter colored by CAMEO); bottom — dual-handle range scrubber (this IS the app-wide tick scrubber).
- **Interactions:** drag scrubber → update `dragTick` / URL on release; click event dot → select + seek; brush select range → comparison window state.

### 7.2 NetworkView
- **Library:** Sigma v3 + graphology + ForceAtlas2 in a WebWorker (`forceAtlasWorker.ts`).
- **Data:** snapshot's `entities` + `relationships` at current tick.
- **Layout:** FA2 warm-started from previous tick's positions; runs in worker so UI stays responsive.
- **Encoding:** node size = importance (GDP / military budget, normalized); node color = primary domain; edge color = relationship type (alliance=blue, trade=green, conflict=red); halo = selected.
- **Interactions:** click = select (writes `?entity=X` to URL); hover = tooltip with top components; right-click = context menu (Open in Entity panel / Start cascade from here / Filter to domain); drag node = pin against layout; filter UI for relationship types.

### 7.3 ConsequencesView
- **Library:** Sigma (renderer) + elkjs (layout, `layered` algorithm) + custom edge arrowheads.
- **Data:** cascade DAG rooted at a selected event.
- **Layout:** deterministic, cached per (tick, root-event); no animation.
- **Encoding:** node size = impact magnitude; color = domain; shape = confidence (solid=confirmed, hatched=predicted).
- **Interactions:** click = select event; +/- = collapse/expand subtree; breadcrumb from root; "Why did this fire?" popover showing the rule from DuckDB.
- **Fallback:** if ELK exceeds 5s, degrade to dagre with warning surfaced in StatusBar alert counter.

### 7.4 BranchesView
- **Library:** d3-hierarchy tree layout + React SVG (no graph lib).
- **Data:** `useBranches(sessionId)` — parent / fork-point / created-at / last-run-tick.
- **Layout:** vertical git-log style; trunk left, forks right; node = branch tip.
- **Interactions:** click = switch branch; shift-click pair = compare mode (panel splits, shows divergence-over-time); "Fork from tick N" button triggers `useForkBranch` mutation.

### 7.5 EntityView
- **Library:** Apache ECharts — 4-8 small multiples in a CSS grid.
- **Data:** `useEntityHistory(sessionId, branchId, entityId, tickRange)` — time-series of every component.
- **Layout:** summary card top; grid of line charts (one per domain-relevant component) with vertical marker at current tick; "Events affecting this entity" table below (sortable, filterable).
- **Interactions:** click chart at X = seek tick; legend click = toggle metric; brush = zoom range; click event row = seek + highlight.

### 7.6 AccuracyView
- **Library:** ECharts `heatmap` + `@tanstack/react-table` for the signature table.
- **Data:** `/api/calibration/status` (existing), plus `/api/calibration/signatures` (small Phase 7A follow-up for the full matrix).
- **Layout:** heatmap (X = predicted signature components, Y = actual) above; sortable + searchable table below.
- **Interactions:** click heatmap cell → filter table to that pair; click table row → example matches drawer.

## 8. Workspace + session UX

### 8.1 AppShell
```
┌─ TitleBar (40px) ────────────────────────────────────────────────────┐
│ ◱ AISim │ {scenario} #{id} ▾ │ ⎇ {branch} ▾ │ ⌘K  ⚙  ☾             │
├─ Workspace (flex) ───────────────────────────────────────────────────┤
│  [ react-mosaic panels ]                                             │
├─ StatusBar (28px) ───────────────────────────────────────────────────┤
│ ● running · tick 412/1000 · cal 0.873 · ETA 2m │ 3 jobs │ ⚠ 1 alert │
└──────────────────────────────────────────────────────────────────────┘
```

### 8.2 TitleBar
- Logo + app name (home link)
- Session breadcrumb with dropdown: recent sessions, search, "+ New session" (scenario picker modal)
- Branch switcher `⎇` with mini tree, "Fork from current tick" at bottom
- `⌘K` command palette (search entities / branches / events / commands)
- `⚙` global settings (theme, shortcuts, coefficient overrides link)
- `☾` theme toggle

### 8.3 StatusBar
- Current tick indicator (dot + `tick N/M` + inline mini-scrubber for quick seek without opening Timeline)
- Calibration pulse (clicks to Accuracy view)
- Job queue pill (popover with progress bars + cancel buttons)
- Alert counter (non-zero only on issues)

### 8.4 Session creation flow
Scenario picker modal, three steps:
1. Choose scenario from `/api/scenarios`
2. (Optional) Override coefficients inline from `/api/coefficients` defaults
3. Choose tick range / duration
→ POST `/api/sessions` → navigate to `/s/{newId}/t/0` → job polls in StatusBar → panels render progressively as ticks appear.

### 8.5 Workspace presets (`View ▾` dropdown)
- **Overview** — Network 50% / Timeline 25% / Consequences 25% (default)
- **Analyst** — Network 40% / Entity 40% / Timeline 20%
- **Calibration** — Accuracy 60% / Timeline 40%
- **Empty** — blank, user adds panels manually
- Custom layouts saveable to LocalStorage (session-independent, keyed by hash)

### 8.6 Panel management
- `+` in tile header → view picker → new panel spawns as split
- `×` to close
- Arrow icon to maximize (fills workspace); click again to restore
- Drag tile header to rearrange (react-mosaic default)
- Double-click title = rename inline (e.g., "China-focus" / "US-focus")
- Right-click → Duplicate (opens second instance with cloned params)

### 8.7 Landing page (no session active)
Large "+ New Session" CTA, recent-sessions list (up to 3), link to full session list.
Keyboard: `⌘N` new, `⌘O` open list, `⌘↑/↓` navigate recents.

### 8.8 Session lifecycle
| State | UX |
|---|---|
| Queued | StatusBar spinner; workspace "Session queued, waiting for worker..." |
| Running | Panels render up to `currentTick`; scrubber caps at `currentTick`; progress + ETA in StatusBar |
| Complete | Scrubber spans full range; all panels fully interactive |
| Failed | Red banner below title bar: error + "View log"; Timeline shows what completed |
| Archived | Read-only; "Re-run" clones into new session |

## 9. Interactivity

### 9.1 Per-panel interactions
| Surface | Pan | Zoom | Hover | Click | Right-click | Drag | Keyboard |
|---|---|---|---|---|---|---|---|
| Sigma (Network, Consequences) | wheel-drag | scroll | tooltip | select | context menu | move node | focus/reset |
| ECharts (Timeline, Entity, Accuracy) | — | data-zoom | tooltip | select point | — | brush range | — |
| Mosaic tiles | drag handle | — | — | — | — | resize / rearrange | — |
| Branches tree | — | — | tooltip | select | compare | — | J/K next |

### 9.2 Cross-panel reactions (flagship)
- **Select entity in Network** → Entity panel seeks to it, Timeline filters its events, Accuracy scopes to its signatures, URL updates `?entity=X`.
- **Drag Timeline scrubber** → Network re-lays out (warm-started FA2), Consequences recomputes, Entity's vertical marker slides, Accuracy stays (summary data).
- **Click event in Timeline swimlane** → Consequences loads cascade rooted at event, seeks to event's tick.
- **Click branch in Branches** → full workspace rebinds to branch; TanStack cache keyed on branch means no flash.

### 9.3 Keyboard surface
- `←/→` step tick ±1, `Shift+←/→` step ±10
- `Space` play/pause (1 tick/sec)
- `G N`, `G T`, `G E` focus Network/Timeline/Entity panel
- `⌘K` command palette
- `?` shortcut reference overlay

## 10. Error handling + loading states

### 10.1 Error boundaries (nested)
```
AppErrorBoundary
  └── AppShell
      └── WorkspaceErrorBoundary
          └── Workspace
              └── Mosaic
                  └── PanelHost
                      └── PanelErrorBoundary   ← per-panel, isolated
                          └── View
```
A crash in one view shows a `PanelError` card; other panels keep working.

### 10.2 Error surface hierarchy
| Level | Used for | UX |
|---|---|---|
| Toast (2-4s) | Transient success/fail | Bottom-right, auto-dismiss |
| Panel-local | One panel's fetch failed | Card in panel: icon + message + Retry |
| Route banner | Session-wide issue | Sticky banner below TitleBar |
| Alert counter | Non-blocking issues | StatusBar `⚠ N` with popover |
| Full-screen | Bootstrap failed | Replaces workspace: "Can't reach API" + Retry |

### 10.3 Loading taxonomy
1. **Cold load** (no cache) → skeleton
2. **Refresh with previous data** → faded previous data + thin top progress bar
3. **Background refetch** (polling) → no visual change

Per-view skeleton shapes defined (Timeline — grey chart + pulsing rail; Network — "Laying out graph..." with FA2 progress; etc.).

**Progressive render** for running sessions: scrubber shows `0 ... currentTick ... N/A (computing)`, panels render up to `currentTick`, polling brings new ticks in without skeleton flash.

### 10.4 Specific scenarios
| Scenario | Surface | Message / Action |
|---|---|---|
| API unreachable (bootstrap) | Full-screen | "Can't reach API" / Retry, Settings |
| Tick not yet computed | Panel-local | "Tick N not yet available. Latest: K" / "Seek to K" |
| Session failed | Banner + Timeline | "Failed at tick X: {error}" / "View log", "Re-run from tick X-1" |
| Graph too dense | Panel-local (Network) | "Showing top 500 by degree" / "Show all" |
| ELK timeout (>5s) | Panel-local (Consequences) | "Cascade layout too complex" / fallback to dagre |
| Sigma WebGL unavailable | Panel-local | "WebGL required" / canvas-fallback mode |
| Coefficient fetch failed | Inline in scenario picker | "Using defaults" / Retry |
| Calibration stale | Alert counter | "Last updated 47 min ago" → Accuracy view |

### 10.5 Graceful degradation
- ELK fails → dagre
- WebGL unavailable → Sigma canvas renderer
- FA2 worker fails → synchronous main-thread layout
- All degradations log to StatusBar alert counter (no silent degradation)

### 10.6 Offline
- `navigator.onLine` + TanStack Query `networkMode: 'online'`.
- Offline: StatusBar `⚠ Offline`; queries pause; cached data stays visible.
- Reconnect: auto-resume + background refetch of stale queries.

### 10.7 Empty states
| View | State |
|---|---|
| Workspace (no session) | Landing page |
| Network (no matches) | "No entities match filter" / Clear |
| Consequences (no cascade) | "Seek to an event to view its cascade" + event picker |
| Branches (only main) | "Fork to explore alternatives" CTA |
| Entity (none selected) | "Select an entity in the Network panel or use ⌘K" |
| Accuracy (no cal data) | "Calibration hasn't run yet" + link |
| Session list (empty) | "+ Run your first scenario" |

## 11. Testing strategy

### 11.1 Tooling
- **Vitest** — test runner
- **@testing-library/react** + **user-event v14** — component/interaction tests
- **MSW v2** — API mocking at network layer
- **Playwright** — E2E smoke tests
- **@axe-core/playwright** — accessibility
- **c8 coverage** — informational, not CI-gated

No Storybook (maintenance tax without a design-system use case).

### 11.2 Boundaries
- **Tested directly:** option/config builders (pure), query hooks (with MSW), Zustand stores, URL serialization roundtrip, panel dispatch, cross-panel selection propagation.
- **Mocked at the boundary:** `sigma`, `graphology`, `echarts-for-react`, `elkjs`. Tests assert the data we pass in, not the pixels rendered.
- **Not tested (library responsibility):** react-mosaic drag/drop, React Router matching, TanStack Query cache internals, ECharts rendering, Sigma WebGL.

### 11.3 Coverage targets (informational)
| Category | Goal |
|---|---|
| Pure utils (serializers, builders) | 90%+ |
| Zustand stores | 80%+ |
| Query hooks | 80%+ (happy + error) |
| View components | 60%+ (render + one interaction) |
| Overall | ~70% |

### 11.4 E2E smoke (4-6 tests)
- `create-session.spec.ts` — queued → running → complete
- `seek-tick.spec.ts` — drag scrubber, verify all panels update
- `fork-branch.spec.ts` — fork from tick, verify branch appears, verify navigation
- `a11y.spec.ts` — axe-core on landing + workspace, 0 serious/critical violations
- (Optional) `share-link.spec.ts` — copy URL, open in new tab, workspace restores
- (Optional) `error-recovery.spec.ts` — API goes down, recovers, queries resume

### 11.5 MSW scenarios
- `happyBaseline` — completed session, all endpoints nominal
- `runningSession` — session at tick 200/1000, job running
- `failedSession` — job failed at tick 47
- `emptyDashboard` — no sessions
- `denseGraph` — 1200 entities, tests fallback rendering
- `apiDown` — bootstrap failure

### 11.6 CI pipeline target
```
npm run lint          # eslint + @typescript-eslint
npx tsc --noEmit
npm run test          # vitest run
npm run build         # vite build
npx playwright test   # smoke
```
Total target: <3 minutes.

## 12. Performance budget (soft)

| Metric | Target |
|---|---|
| Initial JS gzipped (excl. lazy routes) | ≤ 250kB |
| Total workspace bundle all views lazy-loaded | ≤ 1.5MB gzipped |
| Lighthouse performance (local dev build) | ≥ 80 |
| Network graph first-paint (200 nodes) | ≤ 2s |
| Tick scrubber drag latency | ≤ 50ms/frame |

Measured manually / via `vitest bench` for algorithmic pieces. Not enforced in CI.

## 13. Dependencies (phase deltas)

**Added:**
- `react-mosaic-component`
- `sigma` + `graphology` + `graphology-layout-forceatlas2`
- `elkjs`
- `echarts` + `echarts-for-react`
- `d3-hierarchy`
- `@tanstack/react-query` + `@tanstack/react-table`
- `zustand`
- `react-router` v7
- `msw` v2, `@testing-library/react`, `@testing-library/user-event`, `playwright`, `@axe-core/playwright`

**Removed:**
- `recharts`
- (existing) `axios` — replaced by `fetch` wrapper in `api/client.ts`

**Retained:**
- React 19, TypeScript 5.9, Vite 8

## 14. Open items for the implementation plan

These are known small gaps that the implementation plan should close:

1. **`/api/calibration/signatures` endpoint** — Phase 7A exposes `top_path_signatures` but not the full heatmap matrix. Small Phase 7A follow-up (~20 lines, new `calibration.py` router returning `[{predicted, actual, confirmed, missed}]`).
2. **`/api/sessions/{id}/events?range=<from>-<to>` endpoint** — Timeline swimlane needs a windowed event-stream endpoint. Plan should add it (assume not present); no-op if already exposed.
3. **`/api/sessions/{id}/consequences?event_id=<eid>&tick=<t>`** — Consequences view's cascade DAG; wraps the existing `ConsequenceEngine.cascade()` call. Plan should add it.
4. **`/api/jobs/{id}/cancel`** — needed by `useCancelJob` mutation. Plan should add it if not present in Phase 7A.
5. **URL panel-layout size** — base64url(JSON) of a non-trivial workspace could approach URL length limits (~2048 chars typical proxy cap). Plan should measure a 6-panel layout; if it exceeds 1500 chars, implement a LocalStorage-keyed short token (hash the layout JSON, store JSON locally, put hash in URL, dereference on load, fall back to default-Overview if hash isn't found locally).
6. **ForceAtlas2 worker convergence criterion** — pick a tick budget that stops the worker before it spins forever on dense graphs. Plan should benchmark at 200 and 1000 entities; target ≤ 2s for 200, ≤ 8s for 1000, with visible progress in the skeleton.

## 15. Implementation phases (for the plan)

The plan should sequence work so each milestone is demoable:

1. **Scaffold** — delete old, new file tree, Vite + Router + Query providers, theme tokens, empty AppShell
2. **Session list + landing + create flow** — MSW-backed end-to-end before any visualization
3. **Timeline view (flagship)** — ECharts + scrubber + URL tick binding; proves data flow
4. **Network view** — Sigma + FA2 + selection + cross-panel link to Timeline
5. **Entity view** — ECharts grid + cross-panel from Network
6. **Workspace shell — react-mosaic integration, panel management, layout serialization**
7. **Branches view + fork mutation**
8. **Consequences view** — ELK + Sigma shared rendering
9. **Accuracy view** — heatmap + signature table
10. **StatusBar polling, error/loading polish, keyboard shortcuts, command palette**
11. **E2E smoke suite + a11y**
12. **Bundle-size audit + performance budget check**
