# AISim — Mathematical World Simulator

## What This Is

A computational engine for modeling real-world interdependencies across 13 domains
(economics, military, climate, energy, demographics, geopolitics, finance, social,
technology, media, regulatory, corporate). Uses an Entity-Component-System (ECS)
architecture backed by `esper` with DuckDB-driven rules, event propagation, and
Monte Carlo sensitivity analysis.

## Stack

- **Python 3.11+** — simulation engine, CLI, FastAPI API server
- **React 19 + TypeScript** — dashboard in `dashboard/` (Vite, Recharts)
- **Key deps**: esper (ECS), networkx (dependency graphs), scipy (optimization),
  pydantic (models), duckdb (rules engine), pyarrow (Parquet provenance)

## Commands

```bash
# Run tests
pytest

# Run a scenario
python -m aisim run scenarios/baseline.yaml

# Run with sensitivity analysis
python -m aisim run scenarios/baseline.yaml --sensitivity gdp_growth --runs 20

# Calibrate against real data
python -m aisim calibrate scenarios/replay_2020_2022.yaml --target data/world_2026

# Ingest GDELT events
python -m aisim ingest --days 7

# Dashboard
cd dashboard && npm run dev

# Dashboard build
cd dashboard && tsc -b && vite build
```

## Architecture

```
aisim/
  engine/         # Core: ECS (WorldState), EventBus, DependencyGraph, PropagationEngine, RulesEngine, Clock
  domains/        # Domain protocols: handle_event(), update_continuous(), check_thresholds()
  components/     # Pydantic dataclasses attached to entities (Economy, Military, Climate, etc.)
  data/           # Entity registry YAML, rules YAML, relationship definitions
  calibration/    # Auto-calibration via scipy.optimize, coefficients system
  analysis/       # Post-run analysis tools
  api.py          # Public API: run(), sensitivity(), Result
  api_server.py   # FastAPI REST server for dashboard
  cli.py          # CLI entry point
scenarios/        # YAML scenario definitions
dashboard/        # React TypeScript frontend
tests/            # Mirrors source structure
```

## Conventions

### Python
- Type hints on all public functions
- `from __future__ import annotations` at top of every module
- Pydantic dataclasses for components with `_BOUNDS` dicts for clamping
- Domain classes follow the `Domain` protocol: `name`, `owns`, `reads`,
  `heartbeat_interval`, `handle_event()`, `update_continuous()`, `check_thresholds()`
- Bounded arithmetic: all numeric state changes go through PropagationEngine
  which clamps values to registered bounds

### Testing
- `pytest` from project root, testpaths = `tests/`
- Mirror source structure in test directories
- Integration tests in `tests/test_integration.py`

### Data
- Entity definitions in `aisim/data/entities/` (YAML)
- Rules in `aisim/data/rules/` (YAML, loaded into DuckDB at init)
- Scenarios in `scenarios/` (YAML)
- Coefficients are tunable multipliers managed by `Coefficients` class

### Dashboard
- React 19 + TypeScript strict mode
- Recharts for visualization
- Axios for API calls to FastAPI backend

## Critical Invariants

- Every numeric field on a component MUST have bounds registered via `register_bounds()`
- Entities are created in registry order — ID assignment is deterministic
- WorldState uses named esper contexts — multiple worlds can coexist
- Domain `owns` lists must be disjoint — no two domains own the same component type
- Events propagate through the DependencyGraph — direct cross-domain mutation is forbidden

## Resource Constraints

- Designed for laptop execution — no GPU, no cloud services required
- All data processing uses DuckDB (in-process) — no external database
- Keep memory footprint reasonable for ~200 entity simulations
