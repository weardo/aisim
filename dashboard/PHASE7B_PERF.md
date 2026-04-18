# Phase 7B Bundle Audit — Performance Summary

Audit date: 2026-04-18
Tool: `vite build` (Vite 6.4.2), gzip sizes measured via `gzip.compress()` on dist assets.

---

## Build outcome

Build **passes** after fixing four pre-existing TS errors that blocked `tsc -b`:

| Error | Fix applied |
|---|---|
| `import.meta.env` unknown (`src/api/client.ts`) | Added `"types": ["vite/client"]` to `tsconfig.app.json` |
| `graphology` graph methods missing (7 files) | Installed missing peer dep `graphology-types` |
| `MosaicWindow path` typed as `unknown[]` (`PanelHost.tsx`) | Changed to `MosaicBranch[]` |
| `vite.config.ts: test` not in `UserConfigExport` | Added `// @ts-expect-error` (vitest augments vite types at runtime via module augmentation; the chunk `.d.ts` is not picked up during `tsc -b`) |

---

## Baseline (before optimization)

All 6 views were statically imported — Rollup emitted a single JS bundle.

| Asset | Raw | Gzipped |
|---|---|---|
| `index.js` (single bundle) | 3,240 kB | **1,014 kB** |
| `index.css` | 452 kB | 48 kB |
| **Total** | 3,692 kB | **1,062 kB** |

Initial JS budget (≤ 250 kB gzip): **FAILED** (4× over)
Total bundle budget (≤ 1,500 kB gzip): PASSED (marginal)

---

## After optimization — route-level lazy loading

Converted all 6 view imports in `registry.tsx` to `React.lazy()` and wrapped `PanelHost.tsx` render in `<Suspense>`. Each view now gets its own chunk.

| Asset | Raw | Gzipped | Notes |
|---|---|---|---|
| `index-*.js` (initial) | 514 kB | **160 kB** | React, react-router, react-mosaic, zustand, react-query |
| `index-*.js` (echarts shared) | 1,053 kB | **348 kB** | Loaded on first timeline/accuracy panel open |
| `ConsequencesView-*.js` | 1,441 kB | **438 kB** | ELK layout engine + sigma.js graph renderer |
| `graphology.esm-*.js` | 160 kB | **38 kB** | Shared graph data structure |
| `NetworkView-*.js` | 13 kB | 4 kB | |
| `BranchesView-*.js` | 8 kB | 3 kB | |
| `EntityView-*.js` | 8 kB | 3 kB | |
| `AccuracyView-*.js` | 3 kB | 2 kB | |
| `TimelineView-*.js` | 2 kB | 1 kB | |
| `theme-*.js` | 0.4 kB | 0.3 kB | |
| `index.css` | 452 kB | **48 kB** | Blueprint.js CSS (needed for mosaic theme) |
| **Total** | 3,654 kB | **1,045 kB** | |

Initial JS budget (≤ 250 kB gzip): **PASSED** (160 kB, 64% of budget)
Total bundle budget (≤ 1,500 kB gzip): **PASSED** (1,045 kB, 70% of budget)

---

## Budget summary

| Metric | Budget | Before | After | Status |
|---|---|---|---|---|
| Initial JS (gzip) | ≤ 250 kB | 1,014 kB | **160 kB** | PASS |
| Total workspace bundle (gzip) | ≤ 1,500 kB | 1,062 kB | **1,045 kB** | PASS |

---

## Optimizations applied

1. **Route-level code splitting** via `React.lazy()` in `src/views/registry.tsx` — all 6 view components are now dynamically imported.
2. **`<Suspense>` boundary** in `src/workspace/PanelHost.tsx` — shows "Loading view…" fallback while the chunk loads.
3. Rollup automatically separated echarts into a shared chunk (loaded by both `TimelineView` and `AccuracyView`).

---

## Known improvement opportunities

### High impact

1. **echarts tree-shaking** — Import from `echarts/core` + individual chart types instead of the full `echarts` package. The shared echarts chunk is currently 348 kB gzip; tree-shaking could reduce it to ~80–120 kB depending on which chart types are used.

2. **ConsequencesView decomposition** — At 438 kB gzip, this chunk contains:
   - `elkjs` (ELK graph layout engine, ~150 kB gzip) — only needed for auto-layout; could be loaded on first layout run
   - `sigma.js` (graph renderer, ~80 kB gzip) — could share the graphology chunk
   - The combined ConsequencesView + NetworkView use sigma; merging their dynamic import timing would save a duplicate load

3. **Blueprint CSS** — The entire `@blueprintjs/core` CSS (48 kB gzip) is bundled because `react-mosaic-component` requires the Blueprint theme. Consider using the `bp5-dark` variables-only CSS if available, or a custom mosaic theme.

### Low impact

4. **`graphology-layout-forceatlas2`** — Currently in the NetworkView chunk (4 kB gzip). Already reasonably sized.

5. **`@tanstack/react-table`** in the initial chunk — small enough (~8 kB gzip contribution) to leave as-is.

---

## First-load experience

With lazy loading, a user opening the app for the first time loads:
- **160 kB JS** (initial) + **48 kB CSS** = **208 kB** to first interactive
- Timeline/Accuracy panel: +348 kB echarts chunk (deferred)
- Consequences panel: +438 kB ELK+sigma chunk (deferred)
- Network/Branches/Entity panels: < 5 kB each (deferred)

This is acceptable for an internal analyst tool running on localhost.
