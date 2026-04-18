"""Bayesian calibration optimizer.

Two-stage approach:
  Stage A: Sensitivity sweep (identify top 8-10 impactful coefficients)
  Stage B: forest_minimize on active coefficients only
"""

from __future__ import annotations

import logging
import json
import os
from dataclasses import fields, asdict
from typing import Any

import numpy as np
from skopt import forest_minimize
from skopt.space import Real

from aisim.calibration.coefficients import Coefficients, save_coefficients
from aisim.components.economy import Economy
from aisim.components.social import Social
from aisim.components.finance import Finance
from aisim.world import World

logger = logging.getLogger("aisim.calibration")

# Field map: calibration target field name -> (ComponentType, attribute_name)
FIELD_MAP = {
    "gdp": (Economy, "gdp"),
    "inflation": (Economy, "inflation"),
    "unemployment": (Economy, "unemployment"),
    "trade_balance": (Economy, "trade_balance"),
    "stability_index": (Social, "stability_index"),
    "unrest_level": (Social, "unrest_level"),
    "interest_rate": (Finance, "interest_rate"),
}

FIELD_WEIGHTS = {
    "gdp": 3.0,
    "inflation": 2.0,
    "unemployment": 2.0,
    "trade_balance": 1.5,
    "stability_index": 1.5,
    "unrest_level": 1.0,
    "interest_rate": 1.0,
}

# Search bounds per coefficient (based on economic literature)
SEARCH_BOUNDS = {
    "military_gdp_drag": (0.0005, 0.005),
    "war_gdp_drag": (0.003, 0.03),
    "energy_inflation_pass": (0.001, 0.006),
    "unrest_gdp_drag": (0.005, 0.05),
    "instability_gdp_drag": (0.01, 0.06),
    "tech_gdp_boost": (0.05, 0.30),
    "digital_infra_boost": (0.0003, 0.003),
    "interest_rate_gdp_drag": (0.001, 0.008),
    "climate_gdp_drag": (0.001, 0.01),
    "corruption_gdp_drag": (0.001, 0.01),
    "business_freedom_boost": (0.001, 0.01),
    "population_gdp_boost": (0.2, 0.8),
    "aging_gdp_drag": (0.0003, 0.003),
    "taylor_smoothing": (0.85, 0.99),
    "exchange_rate_pressure": (0.00001, 0.0001),
    "unemployment_unrest": (0.05, 0.30),
    "inflation_unrest": (0.03, 0.20),
    "disinformation_trust": (0.0003, 0.003),
    "stock_market_trust": (0.01, 0.10),
    "renewable_emission_reduction": (0.001, 0.006),
    "tech_military_boost": (0.00003, 0.0003),
    "deterrence_decay_bonus": (0.001, 0.01),
}


def get_field(world: World, nation_name: str, field_name: str) -> float | None:
    """Get a specific field value from the world state."""
    comp_type, attr_name = FIELD_MAP.get(field_name, (None, None))
    if comp_type is None:
        return None
    try:
        eid = world.registry.id_of(nation_name)
    except KeyError:
        return None
    comp = world.state.get_component(eid, comp_type)
    if comp is None:
        return None
    return getattr(comp, attr_name, None)


def compute_drift(
    world: World,
    targets: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    """Compute weighted drift between simulation state and targets.

    Returns (total_drift, per_nation_drift).
    """
    # Build GDP table from targets for nation weighting
    gdp_table = {n: tfields.get("gdp", 1e9) for n, tfields in targets.items()}
    total_gdp = sum(gdp_table.values()) or 1.0

    total_drift = 0.0
    per_nation: dict[str, float] = {}

    for nation, target_fields in targets.items():
        nation_weight = (gdp_table.get(nation, 1e9) ** 0.5) / (total_gdp ** 0.5)
        nation_drift = 0.0
        count = 0

        for field_name, actual_value in target_fields.items():
            if actual_value == 0:
                continue
            sim_value = get_field(world, nation, field_name)
            if sim_value is None:
                continue
            drift = abs(sim_value - actual_value) / abs(actual_value)
            weight = FIELD_WEIGHTS.get(field_name, 1.0)
            nation_drift += drift * weight
            count += 1

        if count > 0:
            nation_drift /= count
            per_nation[nation] = nation_drift
            total_drift += nation_drift * nation_weight

    # Penalty for any G20 nation exceeding 30% drift
    g20 = {"usa", "china", "japan", "germany", "india", "uk", "france", "italy",
           "brazil", "canada", "russia", "south_korea", "australia", "spain",
           "mexico", "indonesia", "netherlands", "saudi_arabia", "turkey", "argentina"}
    for nation in g20:
        if per_nation.get(nation, 0) > 0.30:
            total_drift += 10.0

    return total_drift, per_nation


def sensitivity_sweep(
    scenario_path: str,
    targets: dict[str, dict[str, float]],
    n_samples: int = 30,
    ticks: int | None = None,
    seed: int = 42,
) -> list[tuple[str, float]]:
    """Stage A: Run random coefficient samples, rank by impact on objective.

    Returns list of (coefficient_name, abs_spearman_rho) sorted by importance.
    """
    from scipy.stats import spearmanr

    rng = np.random.default_rng(seed)
    all_names = list(SEARCH_BOUNDS.keys())

    # Generate random samples within bounds
    samples = []
    objectives = []

    for i in range(n_samples):
        values = {}
        for name in all_names:
            lo, hi = SEARCH_BOUNDS[name]
            values[name] = rng.uniform(lo, hi)
        samples.append(values)

        coeff = Coefficients(**values)
        world = World.from_scenario(scenario_path, coefficients=coeff)
        world.quiet = True
        if ticks:
            world.scenario.duration_ticks = ticks
        world.run()
        drift, _ = compute_drift(world, targets)
        objectives.append(drift)
        world.cleanup()

        logger.info(f"Sensitivity sweep {i+1}/{n_samples}: drift={drift:.4f}")

    # Compute Spearman correlation for each coefficient
    objectives_arr = np.array(objectives)
    results = []
    for name in all_names:
        values_arr = np.array([s[name] for s in samples])
        rho, _ = spearmanr(values_arr, objectives_arr)
        results.append((name, abs(rho) if not np.isnan(rho) else 0.0))

    results.sort(key=lambda x: x[1], reverse=True)
    return results


def optimize(
    scenario_path: str,
    targets: dict[str, dict[str, float]],
    active_params: list[str],
    n_calls: int = 50,
    ticks: int | None = None,
    seed: int = 42,
    log_path: str | None = None,
) -> tuple[dict[str, float], Any]:
    """Stage B: Optimize active coefficients using forest_minimize.

    Returns (optimized_coefficients_dict, skopt_result).
    """
    defaults = Coefficients()
    default_dict = asdict(defaults)

    # Build search space for active params only
    dimensions = [Real(SEARCH_BOUNDS[name][0], SEARCH_BOUNDS[name][1], name=name)
                  for name in active_params]

    log_file = open(log_path, "a") if log_path else None
    iteration = [0]

    def objective(values):
        # Build full coefficient dict: active params from optimizer, rest from defaults
        coeff_dict = dict(default_dict)
        for name, val in zip(active_params, values):
            coeff_dict[name] = val

        coeff = Coefficients(**coeff_dict)
        world = World.from_scenario(scenario_path, coefficients=coeff)
        world.quiet = True
        if ticks:
            world.scenario.duration_ticks = ticks
        world.run()
        drift, per_nation = compute_drift(world, targets)
        world.cleanup()

        iteration[0] += 1
        logger.info(f"Optimize iteration {iteration[0]}/{n_calls}: drift={drift:.4f}")

        if log_file:
            log_file.write(json.dumps({
                "iteration": iteration[0],
                "drift": drift,
                "coefficients": {n: v for n, v in zip(active_params, values)},
            }) + "\n")
            log_file.flush()

        return drift

    result = forest_minimize(
        func=objective,
        dimensions=dimensions,
        n_calls=n_calls,
        n_random_starts=min(10, n_calls // 3),
        random_state=seed,
        verbose=False,
    )

    if log_file:
        log_file.close()

    # Build final optimized dict
    optimized = dict(default_dict)
    for name, val in zip(active_params, result.x):
        optimized[name] = val

    return optimized, result


def run_optimization(
    loss_fn,
    bounds: list,
    n_calls: int = 25,
    random_state: int | None = 42,
) -> dict:
    """Generic Bayesian optimization entry point. Callers supply their own
    loss function (signature: dict[str, float] -> float) and bounds.

    bounds: list of dicts with keys {name, low, high, current (optional)}.

    Returns dict with keys: best_loss, best_coefficients, initial_loss,
    iterations, changes.
    """
    from skopt import gp_minimize
    from skopt.space import Real

    names = [b["name"] for b in bounds]
    dims = [Real(b["low"], b["high"], name=b["name"]) for b in bounds]

    initial_point = [b.get("current", (b["low"] + b["high"]) / 2) for b in bounds]
    initial_coefs = dict(zip(names, initial_point))
    initial_loss = loss_fn(initial_coefs)

    def skopt_wrapper(params):
        return loss_fn(dict(zip(names, params)))

    result = gp_minimize(
        skopt_wrapper, dims,
        n_calls=n_calls, n_initial_points=min(5, n_calls),
        random_state=random_state,
    )
    best_coefs = dict(zip(names, result.x))
    changes = {
        name: (initial_coefs[name], best_coefs[name])
        for name in names
        if initial_coefs[name] != best_coefs[name]
    }
    return {
        "initial_loss": initial_loss,
        "best_loss": result.fun,
        "best_coefficients": best_coefs,
        "iterations": n_calls,
        "changes": changes,
    }


def calibrate(
    scenario_path: str,
    targets: dict[str, dict[str, float]],
    n_sensitivity: int = 30,
    n_optimize: int = 50,
    top_k: int = 8,
    ticks: int | None = None,
    output_dir: str = "calibration",
    seed: int = 42,
) -> dict[str, Any]:
    """Full calibration pipeline: sensitivity sweep -> optimize -> save results.

    Returns dict with 'coefficients', 'drift', 'per_nation_drift', 'active_params'.
    """
    os.makedirs(output_dir, exist_ok=True)

    # Stage A: Sensitivity sweep
    logger.info(f"Stage A: Sensitivity sweep ({n_sensitivity} samples)...")
    ranked = sensitivity_sweep(
        scenario_path, targets,
        n_samples=n_sensitivity, ticks=ticks, seed=seed,
    )

    # Select top-K most sensitive coefficients
    active_params = [name for name, rho in ranked[:top_k]]
    logger.info(f"Active parameters ({len(active_params)}): {active_params}")
    logger.info(f"Fixed parameters: {[name for name, _ in ranked[top_k:]]}")

    # Save sensitivity results
    with open(os.path.join(output_dir, "sensitivity.json"), "w") as f:
        json.dump([{"name": n, "rho": r} for n, r in ranked], f, indent=2)

    # Stage B: Optimize active coefficients
    logger.info(f"Stage B: Optimizing {len(active_params)} coefficients ({n_optimize} calls)...")
    log_path = os.path.join(output_dir, "optimization_log.jsonl")
    optimized_dict, result = optimize(
        scenario_path, targets,
        active_params=active_params,
        n_calls=n_optimize, ticks=ticks, seed=seed,
        log_path=log_path,
    )

    # Build final coefficients and compute drift
    final_coeff = Coefficients(**optimized_dict)
    world = World.from_scenario(scenario_path, coefficients=final_coeff)
    world.quiet = True
    if ticks:
        world.scenario.duration_ticks = ticks
    world.run()
    final_drift, per_nation = compute_drift(world, targets)
    world.cleanup()

    # Save results
    save_coefficients(final_coeff, os.path.join(output_dir, "coefficients.yaml"))

    with open(os.path.join(output_dir, "results.json"), "w") as f:
        json.dump({
            "total_drift": final_drift,
            "per_nation_drift": per_nation,
            "active_params": active_params,
            "best_objective": float(result.fun),
            "iterations": n_sensitivity + n_optimize + 1,
        }, f, indent=2)

    logger.info(f"Calibration complete: drift={final_drift:.4f}")
    logger.info(f"Results saved to {output_dir}/")

    return {
        "coefficients": final_coeff,
        "drift": final_drift,
        "per_nation_drift": per_nation,
        "active_params": active_params,
    }
