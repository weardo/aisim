from __future__ import annotations

import os
import tempfile

import duckdb
import pytest

from aisim.evolution.impact_table import ImpactRule, ImpactTable


@pytest.fixture
def duck_conn():
    return duckdb.connect(":memory:")


def test_static_yaml_loads_rules(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    rules = tbl.resolve("sanction_imposed", source=0, target=1, world_state=None)
    assert any(r.component == "Economy" and r.field == "gdp"
               and r.direction == -1 for r in rules)


def test_unknown_event_falls_back_to_coarse_bucket(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    rules = tbl.resolve("completely_made_up_event", source=0, target=1,
                        world_state=None)
    # Fallback returns SOMETHING — not empty
    assert len(rules) >= 1


def test_counter_increment_and_strength_smoothing(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    assert tbl.strength_for("sanction_imposed", "Economy", "gdp", -1) is None

    for _ in range(5):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    # Still returns None because <20 samples
    assert tbl.strength_for("sanction_imposed", "Economy", "gdp", -1) is None

    for _ in range(20):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    s = tbl.strength_for("sanction_imposed", "Economy", "gdp", -1)
    assert s is not None and s > 0.5


def test_counter_mixed_outcomes_gives_intermediate_strength(duck_conn):
    tbl = ImpactTable(duck_conn=duck_conn)
    for _ in range(15):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=True)
    for _ in range(15):
        tbl.increment_counter("sanction_imposed", "Economy", "gdp", -1,
                              confirmed=False)
    s = tbl.strength_for("sanction_imposed", "Economy", "gdp", -1)
    # Beta-binomial with prior_weight=10 pulls intermediate value
    assert 0.4 < s < 0.75


def test_impact_rule_equality():
    a = ImpactRule(component="Economy", field="gdp", direction=-1,
                   strength=0.7, applies_to="target")
    b = ImpactRule(component="Economy", field="gdp", direction=-1,
                   strength=0.7, applies_to="target")
    assert a == b
