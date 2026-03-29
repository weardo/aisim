import math
from aisim.engine.graph import DependencyGraph, TRANSFER_FUNCTIONS


def test_add_dependency_and_get_affected():
    g = DependencyGraph()
    g.add_dependency(upstream=0, downstream=1, dep_type="trade_dependency",
                     weight=0.15, component_read="Economy.trade_balance",
                     component_write="Economy.gdp", transfer_function="linear_dampened")
    affected = g.get_affected(0)
    assert len(affected) == 1
    assert affected[0]["downstream"] == 1
    assert affected[0]["weight"] == 0.15


def test_get_affected_no_outgoing():
    g = DependencyGraph()
    g.add_dependency(upstream=0, downstream=1, dep_type="trade", weight=0.1,
                     component_read="a", component_write="b", transfer_function="proportional")
    assert g.get_affected(1) == []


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


def test_multiple_affected_entities():
    g = DependencyGraph()
    g.add_dependency(upstream=0, downstream=1, dep_type="trade", weight=0.15,
                     component_read="a", component_write="b", transfer_function="proportional")
    g.add_dependency(upstream=0, downstream=2, dep_type="trade", weight=0.20,
                     component_read="a", component_write="b", transfer_function="proportional")
    affected = g.get_affected(0)
    assert len(affected) == 2
    downstream_ids = {a["downstream"] for a in affected}
    assert downstream_ids == {1, 2}
