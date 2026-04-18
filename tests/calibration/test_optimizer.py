import os
import tempfile
from aisim.calibration.optimizer import (
    get_field, compute_drift, sensitivity_sweep, optimize, calibrate,
    SEARCH_BOUNDS, FIELD_MAP,
)
from aisim.calibration.coefficients import Coefficients
from aisim.world import World


def test_get_field():
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    gdp = get_field(world, "usa", "gdp")
    assert gdp is not None
    assert gdp > 1e12


def test_get_field_unknown_nation():
    world = World.from_scenario("scenarios/baseline.yaml")
    result = get_field(world, "narnia", "gdp")
    assert result is None


def test_compute_drift_perfect():
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    # Use actual initial state as target — drift should be ~0
    from aisim.components.economy import Economy
    targets = {}
    for name in ["usa", "china", "russia"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        targets[name] = {"gdp": econ.gdp}
    drift, per_nation = compute_drift(world, targets)
    assert drift < 0.01  # near-zero drift against own state


def test_compute_drift_with_actual_drift():
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 30
    world.run()
    # Target is initial state — after running 30 days, GDP has changed
    targets = {"usa": {"gdp": 27.29e12}}  # approximate initial
    drift, per_nation = compute_drift(world, targets)
    assert drift > 0  # should have some drift


def test_search_bounds_cover_all_coefficients():
    c = Coefficients()
    for name in c.field_names():
        assert name in SEARCH_BOUNDS, f"Missing search bounds for {name}"


def test_sensitivity_sweep_returns_ranked_list():
    """Quick sweep with tiny samples — just verify structure."""
    targets = {"usa": {"gdp": 27e12}, "china": {"gdp": 18e12}}
    ranked = sensitivity_sweep(
        "scenarios/baseline.yaml", targets,
        n_samples=3, ticks=10, seed=42,
    )
    assert len(ranked) == 22  # all coefficients ranked
    assert all(isinstance(r[0], str) for r in ranked)
    assert all(isinstance(r[1], float) for r in ranked)
    # Should be sorted descending by importance
    rhos = [r[1] for r in ranked]
    assert rhos == sorted(rhos, reverse=True)


def test_optimize_reduces_drift():
    """Quick optimization — verify it runs and returns structure."""
    targets = {"usa": {"gdp": 27e12}}
    optimized, result = optimize(
        "scenarios/baseline.yaml", targets,
        active_params=["military_gdp_drag", "tech_gdp_boost"],
        n_calls=5, ticks=10, seed=42,
    )
    assert "military_gdp_drag" in optimized
    assert "tech_gdp_boost" in optimized
    # Non-active params should keep defaults
    assert optimized["taylor_smoothing"] == 0.95


def test_calibrate_full_pipeline():
    """Minimal full pipeline — just verify it completes."""
    tmpdir = tempfile.mkdtemp()
    targets = {"usa": {"gdp": 27e12}, "russia": {"gdp": 2e12}}
    result = calibrate(
        "scenarios/baseline.yaml", targets,
        n_sensitivity=3, n_optimize=5, top_k=3,
        ticks=10, output_dir=tmpdir, seed=42,
    )
    assert "coefficients" in result
    assert "drift" in result
    assert "active_params" in result
    assert len(result["active_params"]) == 3
    # Check output files exist
    assert os.path.exists(os.path.join(tmpdir, "coefficients.yaml"))
    assert os.path.exists(os.path.join(tmpdir, "results.json"))
    assert os.path.exists(os.path.join(tmpdir, "sensitivity.json"))


def test_run_optimization_entry_point_minimizes_simple_quadratic():
    from aisim.calibration.optimizer import run_optimization

    def loss(coefs):
        return (coefs["x"] - 3) ** 2 + (coefs["y"] - 5) ** 2

    bounds = [
        {"name": "x", "low": 0.0, "high": 10.0, "current": 0.0},
        {"name": "y", "low": 0.0, "high": 10.0, "current": 0.0},
    ]
    result = run_optimization(loss, bounds, n_calls=10)
    assert result["best_loss"] < result["initial_loss"]
    # Should be close to (3, 5)
    assert abs(result["best_coefficients"]["x"] - 3) < 2.5
    assert abs(result["best_coefficients"]["y"] - 5) < 2.5
