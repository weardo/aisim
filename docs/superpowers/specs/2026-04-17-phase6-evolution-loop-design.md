# Phase 6 — Evolution Loop (GDELT + Prediction Matching + Self-Calibration)

**Status:** Design approved; ready for implementation plan
**Date:** 2026-04-17
**Depends on:** Phases 1-5 (all merged to `main`)
**Parent spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` § 8

## 1. Goal

Close the **predict → observe → compare → calibrate** loop so AISim stops being a
closed-world simulator and becomes a reality-anchored learning system.

Analysts should be able to:

- Ingest real-world events from GDELT into a queryable archive.
- Run a scenario that replays GDELT events so aisim's state reflects observed
  reality, not just scripted YAML events.
- Ask "did our predictions pan out?" — the system matches predicted `AFFECTS`
  edges against observed GDELT events, producing `CONFIRMED_BY` edges and a
  `MatchReport`.
- Trigger periodic recalibration that tunes domain coefficients using accumulated
  prediction accuracy + event-reproduction signals, not synthetic targets.
- See the system's accuracy improve over time via a self-calibrating impact
  table that learns which observations confirm which predictions.

## 2. Design Decisions

Seven load-bearing decisions were made during brainstorming. Each recorded with
its rationale so future readers can evaluate edge cases without re-deriving the
choice.

### 2.1 Phase scope — one monolithic spec

The evolution loop is 3-4 arguably-independent subsystems (GDELT ingestion,
prediction matcher, fast learning, slow learning). We keep them in one spec
because their contracts are tight: PredictionMatcher is meaningless without
structural mutations; fast learning consumes PredictionMatcher output;
slow learning uses fast learning's signals. Splitting would mean each
sub-phase ships with degraded behavior until the next lands.

### 2.2 Ingestion mode — batch + `--follow`

Batch is the primitive: `python -m aisim ingest --days 7 --archive <dir>`
fetches events and writes Parquet. A `--follow` flag wraps batch in a
`sleep(N) + batch` loop for incremental polling. No daemon, no pidfile,
no log rotation. If durable background ingestion is needed, the analyst
runs under `systemd --user` or `nohup`.

Rationale: the laptop-first user profile and the fact that validation
happens offline (matching past predictions against past observations)
both favor batch.

### 2.3 Structural mutation magnitude — Goldstein-weighted + NumMentions confidence

Per-event mutation magnitude = `base_delta[category] * goldstein_factor`,
where `goldstein_factor = |goldstein| / 10` clamped to [0.1, 1.0].
`NumMentions` is used as a confidence signal stored on the mutation log
(via the `observation_confidence` field we extend onto `Mutation` nodes),
NOT folded into structural magnitude.

Rationale: Goldstein is already a normalized severity scale; NumMentions
means "how confident should we be this happened" — collapsing both loses
a distinct signal. `base_delta` coefficients become tuning targets for
the slow-learning loop.

### 2.4 Matching horizon — per-component scale factors

Phase 3's AFFECTS edges carry a categorical horizon (`short`/`medium`/`long`).
Phase 6 turns this into a concrete window:

```
window_days = BASE_HORIZON[category] * COMPONENT_SCALE[component]

BASE_HORIZON:      short=7, medium=30, long=180
COMPONENT_SCALE:   fast=0.5, medium=1.0, slow=2.0, very_slow=5.0
```

Default component tiers:

| Tier | Scale | Components |
|---|---|---|
| Fast | 0.5 | Finance, Media, Social, BehaviorProfile |
| Medium | 1.0 | Economy, Regulatory, Energy, Corporate |
| Slow | 2.0 | Military, Demographics, Technology |
| Very slow | 5.0 | Climate, HistoricalContext |

`COMPONENT_SCALE` values are tunable via `aisim/config/phase6.yaml`; the
slow-learning loop can adjust them later based on observed per-component
accuracy.

### 2.5 Accuracy rollup granularity — path-signature level with edge-type fallback

The ConsequenceEngine's AFFECTS edges already carry `path_signature`
(introduced Phase 3). FastLearner tracks accuracy at that granularity:

```
path_signature_counts: (path_signature, confirmed, missed, total)
```

When a signature has `<10` samples, queries fall back to `edge_type_counts`
(keyed on the leading edge type of the signature). When that's also sparse,
fall back to a per-region rollup (`region_counts`). Graceful degradation
across three resolution levels.

### 2.6 Slow-learning loss — hybrid (event F1 + prediction accuracy + G20 drift)

```
loss = 0.4 * event_F1_loss + 0.4 * prediction_accuracy_loss + 0.2 * g20_drift
```

- **Event F1** (weight 0.4): matches aisim-produced events vs. GDELT events
  within ±7 days on same (source, target, type). Prevents pathological
  "predict nothing" optimum.
- **Prediction accuracy** (weight 0.4): `(missed + surprise) / (confirmed + missed + surprise)`.
  Directly rewards accurate AFFECTS predictions. Denominator uses all three
  resolved categories to avoid divide-by-zero when no predictions fire.
  Returns 0.0 when all three are zero (no data).
- **G20 drift penalty** (weight 0.2): existing logic from
  `aisim/calibration/optimizer.py` — penalizes runaway deviations on top-20
  economy GDP trajectories. Acts as anchor.

Weights configurable via `aisim/config/phase6.yaml`.

### 2.7 Matcher strategy — static + domain enrichment + self-calibrated counters

Event → `(component, field, direction, strength)` resolution uses three
layers:

1. **Static prior** (`aisim/data/event_impact_table.yaml`): hand-authored
   defaults, ~15 event types × ~3 entries each.
2. **Per-domain enrichment** (`Domain.event_impact()` protocol method):
   domains can append context-aware impact rules (e.g., `sanction_imposed`
   on an oil-producer additionally hits `Energy.production`).
3. **Self-calibrated counters** (`match_counters` DuckDB table): beta-binomial
   smoothed strength derived from accumulated confirmed/missed counts.
   With `PRIOR_WEIGHT=10`, the learned signal only overwhelms the prior
   after ~20+ samples accumulate. Counter increments are eager (every match
   cycle appends to `confirmed`/`missed` columns). The `prior_strength`
   column — which anchors the beta-binomial smoothing — is rate-limited:
   it can change by at most 20% per slow-calibration cycle, so one anomalous
   week can't flip a mapping even if the raw counter data would imply it.

Fallback for unseen event types: coarse `(entity, domain, direction)` bucket
so matcher never returns empty.

Rationale: static layer gives good day-1 behavior; domain enrichment captures
specialist knowledge where it lives; counters let the matcher improve
autonomously with each match cycle. The combined approach is the evolution
loop's most "Phase 6"-spirited choice — the matcher itself participates in
learning.

## 3. Architecture

### 3.1 Core objects

```
GDELTIngestor          (extended from existing aisim/data/gdelt.py)
  fetch_recent_events(days_back, min_goldstein, max_results)
  save_to_archive(events, archive_path)    -- new
  follow(interval_seconds=900)             -- new

GDELTArchive           (NEW)
  read(date_range: tuple[date, date]) -> iterator[SimEvent]
  write(events: list[dict], date: date) -> Path
  list_dates() -> list[date]
  resolve_entities(events) -> None         -- eid mapping at ingest time

StructuralMutator      (NEW)
  apply(event, graph, world_state, tick, event_id) -> list[StateChange]

PredictionMatcher      (NEW)
  match(observations, pending_predictions, horizon_map) -> MatchReport

ImpactTable            (NEW)
  resolve(event_type, source, target, world_state) -> list[ImpactRule]
  increment_counter(event_type, component, field, direction, outcome)
  strength_for(event_type, component, field, direction) -> float | None

FastLearner            (NEW)
  update(report: MatchReport) -> None

SlowCalibrator         (NEW)
  recalibrate(scenario, archive) -> CalibrationReport
```

### 3.2 New dataclasses

```
ImpactRule
  component: str
  field: str | None        # None for domain-level bucket
  direction: int           # -1, 0, +1
  strength: float          # 0..1
  applies_to: str          # 'source' | 'target'

MatchOutcome
  prediction: PendingPrediction
  observation: SimEvent
  score: float
  horizon_days_used: int

MatchReport
  confirmed: list[MatchOutcome]
  missed: list[PendingPrediction]
  surprise: list[SimEvent]
  pending: list[PendingPrediction]
  def accuracy(self) -> float

PendingPrediction        (proxy over a Kuzu Prediction node)
  prediction_id: int
  source_event_id: int
  target_eid: int
  component: str
  field: str
  impact: float
  path_signature: str
  confidence: float
  created_tick: float
  pending_until_tick: float

CalibrationReport
  scenario: str
  archive_window: tuple[date, date]
  duration_seconds: float
  iterations: int
  before_loss: float
  after_loss: float
  loss_components_before: dict[str, float]
  loss_components_after: dict[str, float]
  changed_coefficients: dict[str, tuple[float, float]]
  match_counter_updates: dict[str, dict]
  metadata: dict            # git SHA, archive window, etc.
```

### 3.3 Kuzu schema additions

```
NODE TABLE Prediction (
  prediction_id: SERIAL PRIMARY KEY,
  source_event_id: INT64,
  target_eid: INT64,
  component: STRING,
  field: STRING,
  impact: DOUBLE,
  horizon_days: INT,
  confidence: DOUBLE,
  path_signature: STRING,
  created_tick: DOUBLE,
  pending_until_tick: DOUBLE,
  resolution: STRING DEFAULT 'pending'
)

REL TABLE CONFIRMED_BY (
  FROM Prediction TO Event,
  matched_tick: DOUBLE,
  match_strength: DOUBLE,
  match_horizon_used: INT
)
```

Each AFFECTS edge from Phase 3 gets a paired `Prediction` node written in
the same `bulk_create_affects` path. `CONFIRMED_BY` links Prediction to
the GDELT `Event` node that confirmed it. Resolution transitions
`pending → confirmed | missed` on Prediction nodes as matches accumulate.

**SURPRISE outcomes are not a resolution on Prediction** — they describe
an observation (GDELT `Event` node) that confirmed no pending prediction.
This is derived on query, not stored:

```cypher
MATCH (e:Event)
WHERE e.origin = 'gdelt'
  AND NOT EXISTS { MATCH (:Prediction)-[:CONFIRMED_BY]->(e) }
  AND e.tick BETWEEN $window_lo AND $window_hi
RETURN e
```

Using a derived query avoids denormalization (no boolean on every Event
node) and keeps SURPRISE semantics consistent with how it's computed in
`MatchReport.surprise`.

### 3.4 DuckDB schema additions

```
TABLE match_counters (
  event_type VARCHAR, component VARCHAR, field VARCHAR, direction INT,
  confirmed INT DEFAULT 0, missed INT DEFAULT 0, total_samples INT DEFAULT 0,
  prior_strength DOUBLE, last_updated TIMESTAMP,
  PRIMARY KEY (event_type, component, field, direction)
)

TABLE path_signature_counts (
  path_signature VARCHAR PRIMARY KEY,
  confirmed INT DEFAULT 0, missed INT DEFAULT 0
)

TABLE edge_type_counts (
  edge_type VARCHAR PRIMARY KEY,
  confirmed INT DEFAULT 0, missed INT DEFAULT 0
)

TABLE region_counts (
  region VARCHAR PRIMARY KEY,
  confirmed INT DEFAULT 0, missed INT DEFAULT 0
)

VIEW path_signature_accuracy AS
SELECT path_signature, confirmed, missed,
       CASE WHEN confirmed + missed < 10 THEN NULL
            ELSE CAST(confirmed AS DOUBLE) / (confirmed + missed) END AS accuracy
FROM path_signature_counts;

-- similar for edge_type_accuracy, region_accuracy
```

### 3.5 Directory layout additions

```
aisim/
  evolution/                         # NEW package
    __init__.py
    structural_mutator.py
    prediction_matcher.py
    impact_table.py
    fast_learner.py
    slow_calibrator.py
    gdelt_archive.py
  data/
    event_impact_table.yaml          # NEW: Q6 static prior
    regions.yaml                     # NEW: macro-region defs
    gdelt/
      mutation_coefficients.yaml     # NEW: Q2 base_delta
      archive/                       # NEW: Parquet-partitioned archive
        <YYYY-MM-DD>.parquet
      index.json
  config/
    phase6.yaml                      # NEW: learning hyperparameters

data/
  calibration_reports/               # NEW: slow-calibration outputs
    <timestamp>.yaml
    <timestamp>.parquet
```

## 4. Data Flow

### 4.1 GDELT event → graph state

```
GDELT HTTP fetch → gdelt.py::fetch_recent_events()
  → _resolve_entities() sets source_eid/target_eid or NULL
  → GDELTArchive.write(<date>.parquet)
  [at scenario run time]
  → scenario reader loads archive rows within date_range
  → SimEvent(origin="gdelt", payload={goldstein, num_mentions, cameo})
  → EventStream.enqueue
  [during run_to]
  → TickProcessor.process_event
      ├─▶ Domain handlers (existing) → StateChange on components
      ├─▶ StructuralMutator.apply() → Kuzu edge mutations
      └─▶ ConsequenceEngine.cascade() → AFFECTS edges + Prediction nodes
```

### 4.2 Match cycle

```
PredictionMatcher.match(observations_window, pending_predictions)
  for each observation:
    ImpactTable.resolve(event_type, source, target)
      ├─ Layer 1: static YAML
      ├─ Layer 2: per-domain enrichment
      └─ Layer 3: counter-learned strength override
    find matching pending predictions (entity + component + direction + horizon)
    score = rule.strength × obs.confidence × pred.confidence
    if score >= MATCH_THRESHOLD:
      Kuzu: CREATE (Prediction)-[:CONFIRMED_BY]->(Event)
      DuckDB: match_counters[event_type, component, field, direction].confirmed++
  pending past horizon → MISSED, counter.missed++
  observations w/ no match → SURPRISE (logged)
  FastLearner.update(report)
  return MatchReport
```

### 4.3 Slow calibration

```
SlowCalibrator.recalibrate(scenario, archive)
  1. Build coefficient bounds from FastLearner accumulated accuracy
     (well-predicted → tight bounds; poorly-predicted → wide bounds)
  2. skopt.gp_minimize(loss, bounds, n_calls=50)
       per candidate c:
         World.from_scenario(scenario, coefficients=c).run()
         loss = 0.4*event_F1_loss + 0.4*prediction_accuracy_loss + 0.2*g20_drift
  3. Refresh match_counters.prior_strength (rate-limited 20% drift/cycle)
  4. Write coefficients.yaml + calibration_reports/<ts>.{yaml,parquet}
  5. Return CalibrationReport
```

### 4.4 Reproducibility contract

Every stage is deterministic given:
- Same GDELT archive (frozen Parquet, content-addressable by date)
- Same scenario YAML + coefficients
- Same aisim git SHA (logged in report metadata)

No live HTTP during calibration. Archive snapshots are immutable once
written (a later re-fetch creates a new dated file, never overwrites).

## 5. ConsequenceEngine integration

Two touchpoints:

### 5.1 Prediction node creation alongside AFFECTS

`bulk_create_affects` is extended to also create Prediction nodes:

```python
# In graph_store.py::bulk_create_affects
# After existing AFFECTS CREATE:
self._conn.execute(
    "UNWIND $batch AS row "
    "CREATE (:Prediction {prediction_id: DEFAULT, "
    "  source_event_id: row.event_id, target_eid: row.target_eid, "
    "  component: row.component, field: row.field, impact: row.impact, "
    "  horizon_days: row.horizon_days, confidence: row.confidence, "
    "  path_signature: row.path_signature, created_tick: row.tick, "
    "  pending_until_tick: row.pending_until_tick})",
    {"batch": rows_with_pending_until},
)
```

`pending_until_tick` is computed via `BASE_HORIZON[category] * COMPONENT_SCALE[component]`
at write time — ConsequenceEngine does the lookup once, caches nothing.

### 5.2 Confidence weighting reads accuracy rollup

`_base_confidence(hop_depth, path_signature)` queries DuckDB's
`path_signature_accuracy` view. When NULL (sparse), falls through to
`edge_type_accuracy`, then `region_accuracy`, then unchanged prior.

Blending: a single EMA read-side smoothing (`α=0.15`) between the fresh
rollup value and the previous-used value, to prevent jitter. The blend
state is kept in a tiny in-memory dict keyed by `path_signature`.

## 6. CLI additions

```
python -m aisim ingest --days 7 --archive <dir>            [existing, extended]
python -m aisim ingest --follow --interval 900 --archive <dir>   # NEW
python -m aisim ingest --report-unmapped                         # NEW
python -m aisim run <scenario> --event-archive <dir>             # NEW flag
python -m aisim match-predictions <scenario> <archive>           # NEW
python -m aisim recalibrate <scenario> <archive>                 # NEW
```

## 7. File Inventory

### 7.1 New files

| File | Purpose | LOC (est.) |
|---|---|---|
| `aisim/evolution/__init__.py` | Package init | 10 |
| `aisim/evolution/structural_mutator.py` | CAMEO → edge mutations | ~250 |
| `aisim/evolution/prediction_matcher.py` | Matcher + MatchReport | ~300 |
| `aisim/evolution/impact_table.py` | 3-layer resolver + counters | ~200 |
| `aisim/evolution/fast_learner.py` | FastLearner + rollups | ~180 |
| `aisim/evolution/slow_calibrator.py` | SlowCalibrator + loss | ~350 |
| `aisim/evolution/gdelt_archive.py` | Parquet archive R/W | ~200 |
| `aisim/data/event_impact_table.yaml` | Static impact priors | ~100 |
| `aisim/data/regions.yaml` | Macro-region definitions | ~30 |
| `aisim/data/gdelt/mutation_coefficients.yaml` | Q2 base_delta | ~20 |
| `aisim/config/phase6.yaml` | Learning hyperparameters | ~25 |
| `tests/evolution/test_structural_mutator.py` | CAMEO → mutation | ~250 |
| `tests/evolution/test_impact_table.py` | Resolution + counters | ~200 |
| `tests/evolution/test_prediction_matcher.py` | Match classification | ~300 |
| `tests/evolution/test_fast_learner.py` | Rollup updates + EMA | ~180 |
| `tests/evolution/test_slow_calibrator.py` | Loss + coefficients | ~220 |
| `tests/evolution/test_gdelt_archive.py` | Parquet R/W | ~150 |
| `tests/test_evolution_integration.py` | End-to-end | ~250 |

Estimated total: ~3,000 LOC (roughly 1.5k implementation + 1.5k tests).

### 7.2 Modified files

| File | Change |
|---|---|
| `aisim/data/gdelt.py` | Parquet save path, expanded COUNTRY_MAP, `--report-unmapped` support |
| `aisim/cli.py` | Ingest extensions + new `match-predictions` / `recalibrate` subcommands |
| `aisim/scenario.py` | Add `event_archive`, `date_range` optional fields |
| `aisim/world.py` | Load archive into event stream when `scenario.event_archive` set |
| `aisim/engine/graph_store.py` | Prediction node + CONFIRMED_BY schema; bulk writers |
| `aisim/engine/consequence_engine.py` | Paired Prediction creation; accuracy-based confidence weighting |
| `aisim/engine/tick_processor.py` | Route GDELT-origin events to StructuralMutator |
| `aisim/calibration/optimizer.py` | Extract reusable `run_optimization(loss_fn, bounds)` |
| `aisim/api.py` | Expose `match_predictions`, `recalibrate`, `evolution_status` |

## 8. Testing Strategy

### 8.1 Unit tests (fast, no sim)

- **`test_gdelt_archive.py`**: Parquet roundtrip, date-range queries,
  corrupt-file handling, entity resolution at ingest.
- **`test_structural_mutator.py`**: Each CAMEO category produces the correct
  edge mutation with correct magnitude. Goldstein scaling. NumMentions on
  mutation log. Unresolved entities result in no mutation.
- **`test_impact_table.py`**: Static YAML loads correctly. Domain enrichment
  appends. Counter strength override with min-sample floor. Fallback to
  coarse bucket when no rules resolved.
- **`test_prediction_matcher.py`**: CONFIRMED/MISSED/SURPRISE classification.
  Per-component horizon scaling. Match score threshold.
- **`test_fast_learner.py`**: Rollup views update correctly. EMA smoothing
  only at read time. Region rollup uses target entity.

### 8.2 Integration tests

- **`test_evolution_integration.py`**:
  - 5-entity scenario, 30 ticks.
  - Ingest 10 synthetic GDELT events → archive.
  - Run scenario with archive; verify structural edge mutations.
  - Verify AFFECTS + Prediction edges produced.
  - Run PredictionMatcher; verify MatchReport counts.
  - Run FastLearner; verify rollup views populated.
  - Run SlowCalibrator (3-iter budget); verify loss decreased, coefficients changed.

### 8.3 Reproducibility

- **`test_calibration_is_deterministic`**: run SlowCalibrator twice with same
  inputs and skopt seed; assert identical coefficients and loss values.

### 8.4 Regression

- Full pre-Phase-6 suite (390 tests) must pass unchanged.
- No changes to existing tests beyond imports if signatures shift.

## 9. Exit Criteria

1. All new unit + integration tests pass.
2. Full suite green (≥430 tests expected).
3. Zero temp-dir leaks after full suite.
4. All 5 new CLI paths execute end-to-end without error.
5. End-to-end Python demo runs:
   ```python
   from aisim.api import run, match_predictions, recalibrate, evolution_status
   result = run("scenarios/replay_2026_q1.yaml")
   report = match_predictions(result, archive="data/gdelt/archive")
   assert report.accuracy() >= 0.0   # no divide-by-zero on empty
   calib = recalibrate("scenarios/replay_2026_q1.yaml", "data/gdelt/archive")
   assert calib.after_loss <= calib.before_loss
   ```
6. Reproducibility test passes: identical inputs + seed → identical outputs.

## 10. Out of Scope for Phase 6

Explicitly deferred:

- Real-time streaming daemon beyond `--follow` loop
- Dashboard integration (Phase 7)
- GDELT-GKG (Global Knowledge Graph) — events only
- Sub-national actor entities (Kurdish forces, Hamas, etc.) — nation-state only
- ML-based matching (classifier/embedding/counterfactual)
- Envelope-matching paradigm as primary approach
- Retrospective archive revisions
- Auto-map expansion for unmapped countries (manual `COUNTRY_MAP` edits)

## 11. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **Spurious match counter correlations.** Early runs with sparse data could credit unrelated events. | Min-sample floor (20) before counter-learned strength overrides prior. Rate-limited (20%) drift per calibration cycle. Require `score = rule × obs.confidence × pred.confidence ≥ 0.15` before increment. |
| **"Predict nothing" optimum** in slow learning. | Event F1 loss (weight 0.4) in hybrid loss function — collapses if aisim stops producing events. |
| **GDELT schema changes** break ingestion. | `_convert_gdelt_event` returns `None` on any field access failure. Archive includes `gdelt_schema_version` field for forward-compat detection. |
| **Slow calibration duration.** Full sim × 50 scipy iterations can take hours. | `n_calls` default = 25 (not 50). CLI flag `--quick` reduces to 5 for iteration. Calibration can be paused/resumed (skopt supports this). |
| **Kuzu Prediction node explosion.** Every AFFECTS edge gets a paired Prediction; O(millions) on long runs. | Resolution-aging: Predictions with `resolution != 'pending'` older than 1 year can be archived to Parquet and deleted from Kuzu. Out of MVP scope but path is clear. |
| **Match counter table grows unbounded.** Cardinality = event_types × components × fields × directions ≈ 15 × 13 × ~60 × 2 ≈ 23k rows at saturation. | Fine; 23k rows is trivial in DuckDB. |
| **Unmapped countries silently drop.** Analysts may not notice their Syria events aren't being ingested. | `aisim ingest --report-unmapped` surfaces this. Logged at INFO level during scenario replay. |

## 12. Rollout

One feature branch `feat/evolution-loop`. Merge to `main` when exit criteria
pass. No feature flag — all new entry points are opt-in via scenario YAML
fields or new CLI subcommands; existing workflows untouched.
