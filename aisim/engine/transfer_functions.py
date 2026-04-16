from __future__ import annotations

import math
from typing import Callable

TransferFunction = Callable[[float, float, float], float]

TRANSFER_FUNCTIONS: dict[str, TransferFunction] = {
    "linear_dampened": lambda delta, weight, dt: delta * weight * (1 - math.exp(-dt)),
    "threshold": lambda delta, weight, dt: delta * weight if abs(delta) > 0.1 else 0,
    "proportional": lambda delta, weight, dt: delta * weight * dt,
}


def register_transfer_function(name: str, func: TransferFunction) -> None:
    """Register a custom transfer function."""
    TRANSFER_FUNCTIONS[name] = func


def load_transfer_functions_from_config(path: str) -> None:
    """Load transfer function definitions from a YAML config."""
    import yaml
    with open(path) as f:
        config = yaml.safe_load(f) or {}

    for name, params in config.get("functions", {}).items():
        func_type = params.get("type", "linear")

        if func_type == "sigmoid":
            center = params.get("center", 0.5)
            steepness = params.get("steepness", 10)
            def make_sigmoid(c, s):
                return lambda delta, weight, dt: delta * weight * (1 / (1 + math.exp(-s * (abs(delta) - c))))
            register_transfer_function(name, make_sigmoid(center, steepness))

        elif func_type == "capped_linear":
            cap = params.get("cap", 1.0)
            def make_capped(c):
                return lambda delta, weight, dt: min(abs(delta * weight * dt), c) * (1 if delta > 0 else -1)
            register_transfer_function(name, make_capped(cap))

        elif func_type == "exponential_decay":
            half_life = params.get("half_life", 30)
            def make_exp(h):
                return lambda delta, weight, dt: delta * weight * math.exp(-0.693 * dt / h)
            register_transfer_function(name, make_exp(half_life))
