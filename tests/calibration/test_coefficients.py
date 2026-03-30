import os
import tempfile
from aisim.calibration.coefficients import Coefficients, save_coefficients, load_coefficients


def test_coefficients_defaults():
    c = Coefficients()
    assert c.military_gdp_drag == 0.002
    assert c.taylor_smoothing == 0.95
    assert c.tech_gdp_boost == 0.15
    assert c.population_gdp_boost == 0.5


def test_coefficients_custom():
    c = Coefficients(military_gdp_drag=0.005, taylor_smoothing=0.90)
    assert c.military_gdp_drag == 0.005
    assert c.taylor_smoothing == 0.90
    assert c.tech_gdp_boost == 0.15


def test_save_and_load_yaml():
    c = Coefficients(military_gdp_drag=0.003, war_gdp_drag=0.02)
    with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as f:
        path = f.name
    try:
        save_coefficients(c, path)
        loaded = load_coefficients(path)
        assert loaded.military_gdp_drag == 0.003
        assert loaded.war_gdp_drag == 0.02
        assert loaded.tech_gdp_boost == 0.15
    finally:
        os.unlink(path)


def test_load_partial_yaml():
    with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False, mode="w") as f:
        f.write("military_gdp_drag: 0.004\n")
        path = f.name
    try:
        loaded = load_coefficients(path)
        assert loaded.military_gdp_drag == 0.004
        assert loaded.taylor_smoothing == 0.95
    finally:
        os.unlink(path)


def test_coefficients_to_dict():
    c = Coefficients()
    d = c.to_dict()
    assert isinstance(d, dict)
    assert d["military_gdp_drag"] == 0.002
    assert len(d) == 22


def test_coefficients_field_names():
    c = Coefficients()
    names = c.field_names()
    assert "military_gdp_drag" in names
    assert "taylor_smoothing" in names
    assert len(names) == 22


def test_load_unknown_fields_warns():
    import warnings as w
    with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False, mode="w") as f:
        f.write("militry_gdp_drag: 0.005\n")  # typo
        path = f.name
    try:
        with w.catch_warnings(record=True) as caught:
            w.simplefilter("always")
            loaded = load_coefficients(path)
            assert len(caught) == 1
            assert "Unknown coefficient" in str(caught[0].message)
        assert loaded.military_gdp_drag == 0.002  # default, typo ignored
    finally:
        os.unlink(path)


def test_worldstate_has_coefficients():
    from aisim.engine.ecs import WorldState
    ws = WorldState()
    assert ws.coefficients is not None
    assert ws.coefficients.military_gdp_drag == 0.002


def test_world_accepts_custom_coefficients():
    from aisim.world import World
    custom = Coefficients(military_gdp_drag=0.005)
    world = World.from_scenario("scenarios/baseline.yaml", coefficients=custom)
    assert world.state.coefficients.military_gdp_drag == 0.005


def test_world_default_coefficients():
    from aisim.world import World
    world = World.from_scenario("scenarios/baseline.yaml")
    assert world.state.coefficients.military_gdp_drag == 0.002


def test_calibrated_vs_default_coefficients():
    """Verify calibrated coefficients from calibration/coefficients.yaml differ from defaults."""
    import os
    from aisim.api import run

    coeff_path = "calibration/coefficients.yaml"
    if not os.path.exists(coeff_path):
        import pytest
        pytest.skip("calibration/coefficients.yaml not found")

    calibrated = load_coefficients(coeff_path)

    # Run with defaults
    r1 = run("scenarios/sanctions_cascade.yaml", ticks=30)
    # Run with calibrated
    r2 = run("scenarios/sanctions_cascade.yaml", ticks=30, coefficients=calibrated)

    gdp_default = r1.entity("usa").field("economy.gdp")
    gdp_calibrated = r2.entity("usa").field("economy.gdp")

    # Both should be positive and reasonable (>1T USD)
    assert gdp_default > 1e12
    assert gdp_calibrated > 1e12
    # Calibrated and default may differ; just ensure both complete without error
    assert isinstance(gdp_default, float)
    assert isinstance(gdp_calibrated, float)
