import math

from aisim.engine.transfer_functions import (
    TRANSFER_FUNCTIONS,
    load_transfer_functions_from_config,
    register_transfer_function,
)


def test_transfer_function_linear_dampened():
    fn = TRANSFER_FUNCTIONS["linear_dampened"]
    result = fn(delta=-100e9, weight=0.15, dt=1.0)
    expected = -100e9 * 0.15 * (1 - math.exp(-1.0))
    assert abs(result - expected) < 1.0


def test_transfer_function_proportional():
    fn = TRANSFER_FUNCTIONS["proportional"]
    result = fn(delta=-100e9, weight=0.15, dt=1.0)
    assert result == -100e9 * 0.15 * 1.0


def test_transfer_function_threshold_below():
    fn = TRANSFER_FUNCTIONS["threshold"]
    result = fn(delta=0.05, weight=0.5, dt=1.0)
    assert result == 0


def test_transfer_function_threshold_above():
    fn = TRANSFER_FUNCTIONS["threshold"]
    result = fn(delta=0.2, weight=0.5, dt=1.0)
    assert result == 0.2 * 0.5


def test_custom_transfer_function():
    register_transfer_function("test_double", lambda delta, weight, dt: delta * weight * 2)
    assert "test_double" in TRANSFER_FUNCTIONS
    result = TRANSFER_FUNCTIONS["test_double"](100, 0.5, 1.0)
    assert result == 100.0


def test_load_transfer_functions_from_yaml():
    import os
    import tempfile

    import yaml

    config = {"functions": {"my_func": {"type": "capped_linear", "cap": 0.5}}}
    path = tempfile.mktemp(suffix=".yaml")
    with open(path, "w") as f:
        yaml.dump(config, f)
    try:
        load_transfer_functions_from_config(path)
        assert "my_func" in TRANSFER_FUNCTIONS
    finally:
        os.unlink(path)
