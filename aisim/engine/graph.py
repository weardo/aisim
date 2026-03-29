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
