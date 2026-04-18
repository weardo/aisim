from __future__ import annotations

import tempfile

from aisim.components.economy import Economy
from aisim.engine.branch_diff import EdgeDiff, EntityDiff, compute_diff
from aisim.engine.ecs import WorldState
from aisim.engine.graph_store import GraphStore


def _seed_store(prefix: str) -> GraphStore:
    g = GraphStore.create_temp(prefix=prefix)
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    g.add_edge("TRADES_WITH", 0, 1,
               {"volume": 100.0, "tariff_rate": 0.0,
                "dependency_score": 0.5, "weight": 0.5,
                "transfer_fn": "linear", "sectors": "",
                "created_tick": 0.0, "updated_tick": 0.0},
               tick=0.0)
    return g


def test_identical_branches_produce_empty_diff():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    state_a = WorldState("diff_state_a")
    state_b = WorldState("diff_state_b")
    try:
        diff = compute_diff(a, state_a, b, state_b, compared_at_tick=0.0)
        assert diff.entity_diffs == []
        assert diff.edge_diffs == []
    finally:
        a.close()
        b.close()


def test_edge_volume_drift_appears_in_edge_diffs():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    b.update_edge("TRADES_WITH", 0, 1, {"volume": 200.0}, tick=5.0)
    try:
        diff = compute_diff(
            a, WorldState("diff_a"), b, WorldState("diff_b"),
            compared_at_tick=5.0,
        )
        vol_diffs = [d for d in diff.edge_diffs if d.field == "volume"]
        assert len(vol_diffs) == 1
        assert vol_diffs[0].value_a == 100.0
        assert vol_diffs[0].value_b == 200.0
    finally:
        a.close()
        b.close()


def test_component_field_drift_appears_in_entity_diffs():
    a = _seed_store("aisim_diff_a_")
    b = _seed_store("aisim_diff_b_")
    state_a = WorldState("diff_state_a_ecs")
    state_b = WorldState("diff_state_b_ecs")
    # esper 1-indexed IDs — capture via return value
    eid_a = state_a.create_entity()
    _ = state_a.create_entity()
    eid_b = state_b.create_entity()
    _ = state_b.create_entity()
    state_a.add_component(eid_a, Economy(gdp=1000.0, inflation=0.02, unemployment=0.05, trade_balance=0.0, debt_to_gdp=0.5))
    state_b.add_component(eid_b, Economy(gdp=800.0, inflation=0.02, unemployment=0.05, trade_balance=0.0, debt_to_gdp=0.5))
    try:
        diff = compute_diff(a, state_a, b, state_b, compared_at_tick=0.0)
        gdp_diffs = [d for d in diff.entity_diffs
                     if d.component == "Economy" and d.field == "gdp"]
        assert len(gdp_diffs) == 1
        assert gdp_diffs[0].value_a == 1000.0
        assert gdp_diffs[0].value_b == 800.0
        assert gdp_diffs[0].delta == -200.0
    finally:
        a.close()
        b.close()


def test_diff_ordering_is_deterministic():
    """Two compute_diff calls on the same inputs produce byte-identical results."""
    a = _seed_store("aisim_diff_order_a_")
    b = _seed_store("aisim_diff_order_b_")
    b.update_edge("TRADES_WITH", 0, 1, {"volume": 200.0}, tick=5.0)
    b.add_entity(2, "C", "country")
    b.add_edge("TRADES_WITH", 1, 2,
               {"volume": 30.0, "tariff_rate": 0.0,
                "dependency_score": 0.1, "weight": 0.1,
                "transfer_fn": "linear", "sectors": "",
                "created_tick": 0.0, "updated_tick": 0.0},
               tick=0.0)
    try:
        diff1 = compute_diff(a, WorldState("deterministic_a"), b, WorldState("deterministic_b"), compared_at_tick=5.0)
        diff2 = compute_diff(a, WorldState("deterministic_a2"), b, WorldState("deterministic_b2"), compared_at_tick=5.0)
        # EdgeDiff is a dataclass — equality is field-wise
        assert diff1.edge_diffs == diff2.edge_diffs
    finally:
        a.close()
        b.close()


def test_edge_missing_in_b_reported():
    a = _seed_store("aisim_diff_a_")
    b = GraphStore.create_temp(prefix="aisim_diff_b_")
    b.add_entity(0, "A", "country")
    b.add_entity(1, "B", "country")
    try:
        diff = compute_diff(
            a, WorldState("diff_a_missing"), b, WorldState("diff_b_missing"),
            compared_at_tick=0.0,
        )
        assert any(d.value_b is None and d.value_a is not None
                   and d.edge_type == "TRADES_WITH"
                   for d in diff.edge_diffs)
    finally:
        a.close()
        b.close()
