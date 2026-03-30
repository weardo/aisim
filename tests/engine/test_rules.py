from aisim.engine.rules import RuleEngine, TEMPLATES


def test_linear_drag():
    fn = TEMPLATES["linear_drag"]
    # source=0.05 (spending), threshold=0.02, excess=0.03
    # target=10e12 (GDP), coeff=0.002, dt=1, period=365
    result = fn(source_value=0.05, target_value=10e12, coefficient=0.002,
                threshold=0.02, magnitude=0, dt=1.0, period=365, floor=None)
    expected = 10e12 + (-(0.05 - 0.02) * 0.002 * 10e12 * 1.0 / 365)
    assert abs(result - expected) < 1.0


def test_linear_drag_below_threshold():
    fn = TEMPLATES["linear_drag"]
    result = fn(source_value=0.01, target_value=10e12, coefficient=0.002,
                threshold=0.02, magnitude=0, dt=1.0, period=365, floor=None)
    assert result == 10e12  # no effect below threshold


def test_proportional_boost():
    fn = TEMPLATES["proportional_boost"]
    result = fn(source_value=0.7, target_value=10e12, coefficient=0.005,
                threshold=0, magnitude=0, dt=1.0, period=365, floor=None)
    expected = 10e12 + (0.7 * 0.005 * 10e12 * 1.0 / 365)
    assert abs(result - expected) < 1.0


def test_linear_pressure():
    fn = TEMPLATES["linear_pressure"]
    # Additive, no target multiplication
    result = fn(source_value=0.08, target_value=0.2, coefficient=0.15,
                threshold=0.05, magnitude=0, dt=1.0, period=365, floor=None)
    expected = 0.2 + (0.08 - 0.05) * 0.15 * 1.0 / 365
    assert abs(result - expected) < 1e-10


def test_linear_pressure_below_threshold():
    fn = TEMPLATES["linear_pressure"]
    result = fn(source_value=0.03, target_value=0.2, coefficient=0.15,
                threshold=0.05, magnitude=0, dt=1.0, period=365, floor=None)
    assert result == 0.2  # no effect below threshold


def test_self_growth():
    fn = TEMPLATES["self_growth"]
    result = fn(source_value=0, target_value=10e12, coefficient=0,
                threshold=0, magnitude=0.02, dt=1.0, period=365, floor=None)
    expected = 10e12 + 0.02 * 10e12 * 1.0 / 365
    assert abs(result - expected) < 1.0


def test_shock_multiply():
    fn = TEMPLATES["shock_multiply"]
    result = fn(source_value=0, target_value=10e12, coefficient=0,
                threshold=0, magnitude=-0.05, dt=0, period=1, floor=None)
    assert abs(result - 10e12 * 0.95) < 1.0


def test_shock_add():
    fn = TEMPLATES["shock_add"]
    result = fn(source_value=0, target_value=0.5, coefficient=0,
                threshold=0, magnitude=-0.15, dt=0, period=1, floor=None)
    assert abs(result - 0.35) < 1e-10


def test_shock_set():
    fn = TEMPLATES["shock_set"]
    result = fn(source_value=0, target_value=0.8, coefficient=0,
                threshold=0, magnitude=0.3, dt=0, period=1, floor=None)
    assert result == 0.3


def test_decay():
    fn = TEMPLATES["decay"]
    result = fn(source_value=0, target_value=0.5, coefficient=0,
                threshold=0, magnitude=0.02, dt=7.0, period=1, floor=0.0)
    expected = max(0.5 - 0.02 * 7.0, 0.0)
    assert abs(result - expected) < 1e-10


def test_decay_respects_floor():
    fn = TEMPLATES["decay"]
    result = fn(source_value=0, target_value=0.01, coefficient=0,
                threshold=0, magnitude=0.02, dt=7.0, period=1, floor=0.0)
    assert result == 0.0


def test_multiplicative():
    fn = TEMPLATES["multiplicative"]
    result = fn(source_value=0.3, target_value=1e9, coefficient=0.003,
                threshold=0, magnitude=0, dt=90.0, period=90, floor=None)
    expected = 1e9 * (1 - 0.003 * 0.3 * 90.0 / 90.0)
    assert abs(result - expected) < 1.0


def test_pressure():
    fn = TEMPLATES["pressure"]
    result = fn(source_value=-0.03, target_value=1.0, coefficient=0.00005,
                threshold=0, magnitude=0, dt=7.0, period=365, floor=None)
    expected = 1.0 + 0.00005 * (-0.03) * 7.0 / 365
    assert abs(result - expected) < 1e-10


def test_floor_enforce():
    fn = TEMPLATES["floor_enforce"]
    result = fn(source_value=0.1, target_value=0.02, coefficient=0,
                threshold=0, magnitude=0, dt=0, period=1, floor=0.05)
    assert result == 0.05  # enforced to floor


def test_floor_enforce_above():
    fn = TEMPLATES["floor_enforce"]
    result = fn(source_value=0, target_value=0.1, coefficient=0,
                threshold=0, magnitude=0, dt=0, period=1, floor=0.05)
    assert result == 0.1  # already above floor
