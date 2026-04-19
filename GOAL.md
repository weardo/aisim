# AISim — Mission & Goals

## Mission

Build a mathematical world simulator that models complex real-world
interdependencies across geopolitical, economic, military, environmental, and
social domains — enabling scenario exploration, sensitivity analysis, and
calibration against historical data.

## Priorities

1. **Mathematical rigor** — bounded arithmetic, calibrated coefficients,
   reproducible results across runs
2. **Domain coverage** — 13 interconnected domains with realistic cross-domain
   event propagation
3. **Scenario fidelity** — YAML-driven scenarios that can replay historical
   periods and explore hypotheticals
4. **Calibration pipeline** — auto-tune coefficients against real-world data
   using scipy optimization
5. **Accessibility** — CLI for power users, REST API + React dashboard for
   exploration

## Success Criteria

- Baseline scenario produces plausible trajectories across all 13 domains
- Replay scenarios (e.g., 2020-2022) approximate historical outcomes within
  calibrated error bounds
- Sensitivity analysis reveals meaningful parameter dependencies
- New domains/scenarios can be added without modifying engine code
- All tests pass, simulations complete on a standard laptop in <60s

## Known Gaps

- Alliance and trade flow modeling needs expansion
- Cross-domain wiring between some domain pairs is incomplete
- Shadow entity (cartels, lobbying, PMCs) integration is early-stage
- Dashboard visualization covers basic time-series; needs richer drill-down

## Non-Goals

- Real-time prediction or forecasting claims
- GPU-accelerated computation
- Cloud deployment or multi-user infrastructure
