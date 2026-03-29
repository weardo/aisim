# AISim V0.3 — Provenance, Anomaly Detection, Volatility, CLI

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the simulator explainable. Every state change carries its causal chain. Provenance streams to Parquet. DuckDB queries history. Anomaly detection catches oscillations/outliers/bound violations. Volatility scoring tracks turbulence. A proper CLI replaces the hardcoded entry point.

**Architecture:** Builds on V0.2 (5 nations, 2 domains, YAML scenarios, CSV output). Adds a provenance layer that wraps around the TickProcessor, streaming StateChanges to Parquet. DuckDB reads Parquet directly for analytical queries. Anomaly detection runs per-tick as a post-processing step. The CLI uses argparse for subcommands.

**Tech Stack:** Existing + pyarrow (Parquet), duckdb

**Spec:** `docs/superpowers/specs/2026-03-29-aisim-world-simulator-design.md` — Sections 8, 14

---

## File Structure

```
aisim/
├── aisim/
│   ├── analysis/
│   │   ├── __init__.py
│   │   ├── provenance.py       # NEW: ProvenanceStore — in-memory + Parquet streaming
│   │   ├── anomaly.py          # NEW: AnomalyDetector — bounds/oscillation/outlier checks
│   │   └── volatility.py       # NEW: VolatilityTracker — per-entity turbulence scoring
│   ├── engine/
│   │   └── propagation.py      # MODIFY: wire provenance + anomaly + volatility into tick
│   ├── cli.py                  # NEW: argparse CLI with run/trace subcommands
│   ├── world.py                # MODIFY: integrate provenance store
│   └── __main__.py             # MODIFY: delegate to cli.py
├── tests/
│   ├── analysis/
│   │   ├── __init__.py
│   │   ├── test_provenance.py
│   │   ├── test_anomaly.py
│   │   └── test_volatility.py
│   └── test_cli.py
└── pyproject.toml              # MODIFY: add pyarrow, duckdb deps
```

---

### Task 1: Provenance Store

**Files:**
- Create: `aisim/analysis/__init__.py` (empty)
- Create: `aisim/analysis/provenance.py`
- Create: `tests/analysis/__init__.py` (empty)
- Create: `tests/analysis/test_provenance.py`

- [ ] **Step 1: Add deps to pyproject.toml**

Add `"pyarrow>=14.0"` and `"duckdb>=0.10"` to dependencies. Run `.venv/bin/pip install -e ".[dev]"`.

- [ ] **Step 2: Write failing tests**

`tests/analysis/test_provenance.py`:
```python
import os, tempfile
import duckdb
from aisim.engine.event_bus import StateChange
from aisim.analysis.provenance import ProvenanceStore


def _make_changes(n=5):
    return [
        StateChange(
            tick=float(i), entity_id=0, component="Economy", field="gdp",
            old_value=25e12 + i * 1e9, new_value=25e12 + (i + 1) * 1e9,
            domain="economics", trigger="ode:gdp_growth",
        )
        for i in range(n)
    ]


def test_provenance_record_and_query_recent():
    store = ProvenanceStore(memory_depth=10)
    changes = _make_changes(5)
    for c in changes:
        store.record(c)
    recent = store.query_recent(entity_id=0, field="gdp", n=3)
    assert len(recent) == 3
    assert recent[-1].tick == 4.0  # most recent


def test_provenance_parquet_flush():
    tmpdir = tempfile.mkdtemp()
    store = ProvenanceStore(memory_depth=5, parquet_dir=tmpdir, flush_threshold=3)
    changes = _make_changes(5)
    for c in changes:
        store.record(c)
    # Should have flushed at least once (threshold=3, recorded 5)
    parquet_files = [f for f in os.listdir(tmpdir) if f.endswith(".parquet")]
    assert len(parquet_files) >= 1


def test_provenance_duckdb_query():
    tmpdir = tempfile.mkdtemp()
    store = ProvenanceStore(memory_depth=5, parquet_dir=tmpdir, flush_threshold=3)
    for c in _make_changes(10):
        store.record(c)
    store.flush()  # ensure all written

    con = duckdb.connect()
    result = con.execute(
        f"SELECT tick, new_value FROM read_parquet('{tmpdir}/*.parquet') WHERE field='gdp' ORDER BY tick"
    ).fetchall()
    assert len(result) >= 5  # at least the flushed records


def test_provenance_memory_eviction():
    store = ProvenanceStore(memory_depth=3)
    for c in _make_changes(10):
        store.record(c)
    recent = store.query_recent(entity_id=0, field="gdp", n=100)
    assert len(recent) <= 3  # memory_depth caps in-memory
```

- [ ] **Step 3: Implement ProvenanceStore**

`aisim/analysis/provenance.py`:
```python
from __future__ import annotations

import os
from collections import deque
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from aisim.engine.event_bus import StateChange

_SCHEMA = pa.schema([
    ("tick", pa.float64()),
    ("entity_id", pa.int64()),
    ("component", pa.string()),
    ("field", pa.string()),
    ("old_value", pa.string()),  # serialized as string for flexibility
    ("new_value", pa.string()),
    ("domain", pa.string()),
    ("trigger", pa.string()),
    ("caused_by", pa.string()),
])


class ProvenanceStore:
    """In-memory ring buffer + optional Parquet streaming for state change history."""

    def __init__(
        self,
        memory_depth: int = 100,
        parquet_dir: str | None = None,
        flush_threshold: int = 1000,
    ) -> None:
        self._memory: deque[StateChange] = deque(maxlen=memory_depth)
        self._buffer: list[StateChange] = []
        self._parquet_dir = parquet_dir
        self._flush_threshold = flush_threshold
        self._file_counter = 0

        if parquet_dir and not os.path.exists(parquet_dir):
            os.makedirs(parquet_dir)

    def record(self, change: StateChange) -> None:
        self._memory.append(change)
        if self._parquet_dir is not None:
            self._buffer.append(change)
            if len(self._buffer) >= self._flush_threshold:
                self.flush()

    def record_many(self, changes: list[StateChange]) -> None:
        for c in changes:
            self.record(c)

    def query_recent(self, entity_id: int | None = None, field: str | None = None, n: int = 10) -> list[StateChange]:
        results = list(self._memory)
        if entity_id is not None:
            results = [r for r in results if r.entity_id == entity_id]
        if field is not None:
            results = [r for r in results if r.field == field]
        return results[-n:]

    def flush(self) -> None:
        if not self._buffer or not self._parquet_dir:
            return
        table = pa.table({
            "tick": [c.tick for c in self._buffer],
            "entity_id": [c.entity_id for c in self._buffer],
            "component": [c.component for c in self._buffer],
            "field": [c.field for c in self._buffer],
            "old_value": [str(c.old_value) for c in self._buffer],
            "new_value": [str(c.new_value) for c in self._buffer],
            "domain": [c.domain for c in self._buffer],
            "trigger": [c.trigger for c in self._buffer],
            "caused_by": [",".join(c.caused_by) if c.caused_by else "" for c in self._buffer],
        }, schema=_SCHEMA)
        path = os.path.join(self._parquet_dir, f"provenance_{self._file_counter:04d}.parquet")
        pq.write_table(table, path)
        self._file_counter += 1
        self._buffer.clear()

    def close(self) -> None:
        self.flush()
```

- [ ] **Step 4: Run tests, commit**

Run: `.venv/bin/pytest tests/analysis/test_provenance.py -v`
Commit: `git commit -m "feat: ProvenanceStore with in-memory ring buffer and Parquet streaming"`

---

### Task 2: Anomaly Detector

**Files:**
- Create: `aisim/analysis/anomaly.py`
- Create: `tests/analysis/test_anomaly.py`

- [ ] **Step 1: Write failing tests**

`tests/analysis/test_anomaly.py`:
```python
from aisim.analysis.anomaly import AnomalyDetector, Anomaly


def test_oscillation_detection():
    det = AnomalyDetector(oscillation_window=6, oscillation_threshold=4)
    # Feed alternating values: +, -, +, -, +, - = 5 sign flips
    deltas = [1.0, -1.0, 1.0, -1.0, 1.0, -1.0]
    for d in deltas:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    anomalies = det.check(entity_id=0, field="gdp")
    assert any(a.anomaly_type == "oscillation" for a in anomalies)


def test_no_oscillation_for_steady_growth():
    det = AnomalyDetector(oscillation_window=6, oscillation_threshold=4)
    for d in [1.0, 1.1, 1.2, 1.3, 1.4, 1.5]:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    anomalies = det.check(entity_id=0, field="gdp")
    assert not any(a.anomaly_type == "oscillation" for a in anomalies)


def test_outlier_detection():
    det = AnomalyDetector(outlier_sigma=2.0)
    # Normal deltas, then a huge spike
    for d in [1.0, 1.1, 0.9, 1.0, 1.1, 0.9, 1.0]:
        det.record_delta(entity_id=0, field="gdp", delta=d)
    # This should be an outlier
    det.record_delta(entity_id=0, field="gdp", delta=100.0)
    anomalies = det.check(entity_id=0, field="gdp")
    assert any(a.anomaly_type == "outlier" for a in anomalies)


def test_no_outlier_with_insufficient_history():
    det = AnomalyDetector(outlier_sigma=3.0)
    det.record_delta(entity_id=0, field="gdp", delta=100.0)
    anomalies = det.check(entity_id=0, field="gdp")
    assert not any(a.anomaly_type == "outlier" for a in anomalies)
```

- [ ] **Step 2: Implement AnomalyDetector**

`aisim/analysis/anomaly.py`:
```python
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass


@dataclass
class Anomaly:
    entity_id: int
    field: str
    anomaly_type: str  # "oscillation", "outlier", "bound_violation"
    detail: str


class AnomalyDetector:
    """Detects oscillations, outliers, and bound violations in state change deltas."""

    def __init__(
        self,
        oscillation_window: int = 10,
        oscillation_threshold: int = 4,
        outlier_sigma: float = 3.0,
        min_history_for_outlier: int = 5,
    ) -> None:
        self._oscillation_window = oscillation_window
        self._oscillation_threshold = oscillation_threshold
        self._outlier_sigma = outlier_sigma
        self._min_history = min_history_for_outlier
        # (entity_id, field) -> deque of recent deltas
        self._history: dict[tuple[int, str], deque[float]] = {}

    def record_delta(self, entity_id: int, field: str, delta: float) -> None:
        key = (entity_id, field)
        if key not in self._history:
            self._history[key] = deque(maxlen=max(self._oscillation_window, 50))
        self._history[key].append(delta)

    def check(self, entity_id: int, field: str) -> list[Anomaly]:
        anomalies: list[Anomaly] = []
        key = (entity_id, field)
        history = self._history.get(key)
        if not history:
            return anomalies

        # Oscillation: count sign flips in recent window
        recent = list(history)[-self._oscillation_window:]
        if len(recent) >= self._oscillation_window:
            flips = sum(
                1 for i in range(1, len(recent))
                if recent[i] * recent[i - 1] < 0
            )
            if flips >= self._oscillation_threshold:
                anomalies.append(Anomaly(
                    entity_id=entity_id, field=field,
                    anomaly_type="oscillation",
                    detail=f"{flips} sign flips in last {self._oscillation_window} values",
                ))

        # Outlier: last delta vs historical std
        if len(history) >= self._min_history:
            values = list(history)
            last = values[-1]
            prior = values[:-1]
            mean = sum(prior) / len(prior)
            variance = sum((x - mean) ** 2 for x in prior) / len(prior)
            std = math.sqrt(variance) if variance > 0 else 0
            if std > 0 and abs(last - mean) > self._outlier_sigma * std:
                anomalies.append(Anomaly(
                    entity_id=entity_id, field=field,
                    anomaly_type="outlier",
                    detail=f"delta={last:.2e}, mean={mean:.2e}, std={std:.2e}, threshold={self._outlier_sigma}σ",
                ))

        return anomalies

    def check_all(self) -> list[Anomaly]:
        anomalies: list[Anomaly] = []
        for (entity_id, field) in self._history:
            anomalies.extend(self.check(entity_id, field))
        return anomalies
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/analysis/test_anomaly.py -v`
Commit: `git commit -m "feat: AnomalyDetector with oscillation and outlier detection"`

---

### Task 3: Volatility Tracker

**Files:**
- Create: `aisim/analysis/volatility.py`
- Create: `tests/analysis/test_volatility.py`

- [ ] **Step 1: Write failing tests**

`tests/analysis/test_volatility.py`:
```python
import math
from aisim.analysis.volatility import VolatilityTracker


def test_volatility_increases_with_changes():
    vt = VolatilityTracker()
    vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=0, tick=1.0)
    vt.update(current_time=1.0)
    assert vt.get_score(0) > 0


def test_volatility_decays_over_time():
    vt = VolatilityTracker(decay_rate=0.05)
    vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=0, tick=1.0)
    vt.update(current_time=1.0)
    score_at_1 = vt.get_score(0)
    # Advance 10 days with no changes
    vt.update(current_time=11.0)
    score_at_11 = vt.get_score(0)
    assert score_at_11 < score_at_1


def test_volatility_zero_for_unknown_entity():
    vt = VolatilityTracker()
    assert vt.get_score(999) == 0.0


def test_top_volatile_entities():
    vt = VolatilityTracker()
    # Entity 0: many changes, entity 1: few
    for _ in range(10):
        vt.record_change(entity_id=0, tick=1.0)
    vt.record_change(entity_id=1, tick=1.0)
    vt.update(current_time=1.0)
    top = vt.get_top(n=2)
    assert top[0][0] == 0  # entity 0 is most volatile
    assert top[0][1] > top[1][1]
```

- [ ] **Step 2: Implement VolatilityTracker**

`aisim/analysis/volatility.py`:
```python
from __future__ import annotations

import math
from collections import defaultdict


class VolatilityTracker:
    """Tracks per-entity volatility based on state change frequency.

    Score decays exponentially based on elapsed time (not ticks).
    """

    def __init__(self, decay_rate: float = 0.05, self_weight: float = 0.7) -> None:
        self._decay_rate = decay_rate
        self._self_weight = self_weight
        self._scores: dict[int, float] = {}
        self._pending_changes: dict[int, int] = defaultdict(int)  # entity_id -> count since last update
        self._last_update: float = 0.0

    def record_change(self, entity_id: int, tick: float) -> None:
        self._pending_changes[entity_id] += 1

    def update(self, current_time: float) -> None:
        dt = current_time - self._last_update
        if dt <= 0 and not self._pending_changes:
            return

        # Decay existing scores
        if dt > 0:
            decay_factor = math.exp(-self._decay_rate * dt)
            for eid in self._scores:
                self._scores[eid] *= decay_factor

        # Add new change contributions
        for eid, count in self._pending_changes.items():
            current = self._scores.get(eid, 0.0)
            # Normalize: more changes = higher score, capped at 1.0
            change_score = min(count / 10.0, 1.0)
            self._scores[eid] = min(
                current + self._self_weight * change_score, 1.0
            )

        self._pending_changes.clear()
        self._last_update = current_time

    def get_score(self, entity_id: int) -> float:
        return self._scores.get(entity_id, 0.0)

    def get_top(self, n: int = 10) -> list[tuple[int, float]]:
        return sorted(self._scores.items(), key=lambda x: x[1], reverse=True)[:n]
```

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/analysis/test_volatility.py -v`
Commit: `git commit -m "feat: VolatilityTracker with time-based decay"`

---

### Task 4: Wire Provenance + Anomaly + Volatility into World

**Files:**
- Modify: `aisim/world.py` — integrate ProvenanceStore, AnomalyDetector, VolatilityTracker
- Modify: `tests/test_integration.py` — add provenance/anomaly tests

- [ ] **Step 1: Modify World**

Changes to World class:
- `__init__` creates `ProvenanceStore`, `AnomalyDetector`, `VolatilityTracker`
- `from_scenario` accepts `parquet_dir` parameter (optional)
- After each tick's changes, call `provenance.record_many(changes)`, feed deltas to `anomaly_detector.record_delta(...)`, feed change counts to `volatility.record_change(...)`, then `volatility.update(current_time)`
- After each tick, call `anomaly_detector.check_all()` and print any anomalies
- `close()` method flushes provenance and closes CSVRecorder
- Expose `provenance`, `anomaly_detector`, `volatility` as public attributes

- [ ] **Step 2: Add integration tests**

```python
def test_provenance_recorded():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.run()
    recent = world.provenance.query_recent(entity_id=None, field="gdp", n=5)
    assert len(recent) > 0


def test_volatility_highest_for_russia():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.run()
    top = world.volatility.get_top(n=5)
    # Russia should have high volatility (sanctioned twice)
    entity_ids = [t[0] for t in top]
    russia_id = world.registry.id_of("russia")
    assert russia_id in entity_ids[:3]  # top 3 most volatile


def test_parquet_output():
    import tempfile, os
    tmpdir = tempfile.mkdtemp()
    world = World.from_scenario("scenarios/sanctions_cascade.yaml", parquet_dir=tmpdir)
    world.run()
    world.close()
    parquet_files = [f for f in os.listdir(tmpdir) if f.endswith(".parquet")]
    assert len(parquet_files) >= 1
```

- [ ] **Step 3: Run all tests, commit**

Run: `.venv/bin/pytest -v`
Commit: `git commit -m "feat: wire provenance, anomaly detection, and volatility into World"`

---

### Task 5: CLI with Subcommands

**Files:**
- Create: `aisim/cli.py`
- Modify: `aisim/__main__.py` — delegate to cli
- Create: `tests/test_cli.py`

- [ ] **Step 1: Write failing tests**

`tests/test_cli.py`:
```python
import subprocess, os, tempfile


def test_cli_run():
    result = subprocess.run(
        [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
         "--ticks", "30"],
        capture_output=True, text=True, cwd="/home/astra/aisim",
    )
    assert result.returncode == 0
    assert "EVENT" in result.stdout or "gdp" in result.stdout.lower()


def test_cli_run_with_csv_output():
    path = tempfile.mktemp(suffix=".csv")
    try:
        result = subprocess.run(
            [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
             "--ticks", "30", "--output", path],
            capture_output=True, text=True, cwd="/home/astra/aisim",
        )
        assert result.returncode == 0
        assert os.path.exists(path)
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_cli_run_with_parquet():
    tmpdir = tempfile.mkdtemp()
    result = subprocess.run(
        [".venv/bin/python", "-m", "aisim", "run", "scenarios/sanctions_cascade.yaml",
         "--ticks", "30", "--parquet-dir", tmpdir],
        capture_output=True, text=True, cwd="/home/astra/aisim",
    )
    assert result.returncode == 0
    assert any(f.endswith(".parquet") for f in os.listdir(tmpdir))
```

- [ ] **Step 2: Implement CLI**

`aisim/cli.py`:
```python
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aisim", description="AISim — World Scenario Explorer")
    subparsers = parser.add_subparsers(dest="command")

    # run subcommand
    run_parser = subparsers.add_parser("run", help="Run a simulation scenario")
    run_parser.add_argument("scenario", help="Path to YAML scenario file")
    run_parser.add_argument("--ticks", type=int, default=None, help="Override duration_ticks")
    run_parser.add_argument("--output", "-o", help="Path for CSV output")
    run_parser.add_argument("--parquet-dir", help="Directory for Parquet provenance output")
    run_parser.add_argument("--quiet", "-q", action="store_true", help="Suppress per-tick output")

    args = parser.parse_args(argv)

    if args.command == "run":
        _cmd_run(args)
    else:
        parser.print_help()
        sys.exit(1)


def _cmd_run(args) -> None:
    from aisim.world import World
    from aisim.components.economy import Economy

    world = World.from_scenario(
        args.scenario,
        output_path=args.output,
        parquet_dir=args.parquet_dir,
    )

    if args.ticks:
        world.scenario.duration_ticks = args.ticks

    if args.quiet:
        world.quiet = True

    print("=" * 60)
    print(f"AISim — {world.scenario.name}")
    print(f"Nations: {', '.join(world.nation_names)}")
    print(f"Duration: {world.scenario.duration_ticks} days")
    print("=" * 60)

    world.run()

    print("\n" + "=" * 60)
    print(f"FINAL STATE (Day {world.scenario.duration_ticks})")
    print("=" * 60)
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        if econ:
            print(f"\n{name.upper()}:")
            print(f"  GDP:           ${econ.gdp:.2e}")
            print(f"  Inflation:     {econ.inflation:.2%}")
            print(f"  Unemployment:  {econ.unemployment:.2%}")
            print(f"  Trade Balance: ${econ.trade_balance:.2e}")

    # Volatility summary
    top = world.volatility.get_top(n=5)
    if top:
        print("\nVOLATILITY (top 5):")
        for eid, score in top:
            try:
                name = world.registry.name_of(eid)
            except KeyError:
                name = f"entity_{eid}"
            print(f"  {name}: {score:.3f}")

    world.close()

    if args.output:
        print(f"\nCSV output: {args.output}")
    if args.parquet_dir:
        print(f"Parquet provenance: {args.parquet_dir}")
```

Update `aisim/__main__.py`:
```python
from aisim.cli import main

if __name__ == "__main__":
    main()
```

Note: World needs a `quiet` attribute — when True, `_print_changes` does nothing. Add `self.quiet = False` in `__init__` and check it in `_print_changes`.

- [ ] **Step 3: Run tests, commit**

Run: `.venv/bin/pytest tests/test_cli.py -v`
Run: `.venv/bin/pytest -v` (all tests)
Commit: `git commit -m "feat: CLI with run subcommand, parquet and CSV output options"`

- [ ] **Step 4: Tag release**

```bash
git tag v0.3.0
```
