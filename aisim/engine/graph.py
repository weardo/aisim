from __future__ import annotations

import math
from typing import Any, Callable

import networkx as nx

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
    """Load transfer function definitions from a YAML config.

    Format:
    ```yaml
    functions:
      sigmoid_threshold:
        type: sigmoid
        center: 0.5
        steepness: 10

      delayed_linear:
        type: linear
        delay_days: 30
        weight_multiplier: 0.5
    ```
    """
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


class DependencyGraph:
    """Directed weighted graph modeling structural dependencies between entities.

    Edge direction convention: upstream -> downstream.
    Following outgoing edges from a changed entity finds all entities it affects.
    """

    def __init__(self) -> None:
        self._graph = nx.DiGraph()

    def add_dependency(
        self, upstream: int, downstream: int, dep_type: str, weight: float,
        component_read: str, component_write: str, transfer_function: str,
    ) -> None:
        self._graph.add_edge(
            upstream, downstream, dep_type=dep_type, weight=weight,
            component_read=component_read, component_write=component_write,
            transfer_function=transfer_function,
        )

    def get_affected(self, entity_id: int) -> list[dict[str, Any]]:
        if entity_id not in self._graph:
            return []
        result = []
        for _, downstream, data in self._graph.out_edges(entity_id, data=True):
            result.append({"downstream": downstream, **data})
        return result

    def get_upstream(self, entity_id: int) -> list[dict[str, Any]]:
        if entity_id not in self._graph:
            return []
        result = []
        for upstream, _, data in self._graph.in_edges(entity_id, data=True):
            result.append({"upstream": upstream, **data})
        return result
