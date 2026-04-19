# AISim — Agent Context

## Project

AISim is a mathematical world simulator that models interdependencies across 13
real-world domains. It uses ECS architecture (esper), event-driven propagation,
DuckDB-backed rules, and Monte Carlo sensitivity analysis. The dashboard is a
React/TypeScript app served by a FastAPI backend.

## Key Entry Points

- `aisim/api.py` — `run()`, `sensitivity()`, `Result` (public API)
- `aisim/cli.py` — CLI commands: run, calibrate, ingest
- `aisim/api_server.py` — FastAPI REST endpoints
- `aisim/engine/ecs.py` — `WorldState` (entity-component store)
- `aisim/engine/propagation.py` — `PropagationEngine` (bounded state changes)
- `aisim/engine/rules.py` — DuckDB-driven rules engine
- `aisim/domains/base.py` — `Domain` protocol all domain systems implement

## Working With This Codebase

- Run `pytest` to validate changes — tests mirror source structure
- Scenarios are YAML files in `scenarios/` — start with `baseline.yaml`
- Components live in `aisim/components/` — each has a `_BOUNDS` dict
- Rules are YAML in `aisim/data/rules/` — loaded into DuckDB at startup
- Entity data in `aisim/data/entities/` — countries, orgs, shadow entities
- Coefficients are tunable multipliers — see `aisim/calibration/`

## Constraints

- All state mutations go through PropagationEngine (never mutate components directly)
- Domain `owns` lists must be disjoint
- Entity IDs are deterministic (creation order matters)
- Laptop-only execution — no GPU, no cloud, no external DB
- Dashboard in `dashboard/` — React 19, Vite, Recharts

## Domain List

climate, corporate, demographics, economics, energy, finance, geopolitics,
media, military, regulatory, social, technology
