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


import os
import tempfile
import duckdb
from aisim.engine.ecs import WorldState
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.social import Social
from aisim.scripts.create_rules_db import create_database


def _make_test_db_with_rule():
    """Create a temp DB with one test rule."""
    path = tempfile.mktemp(suffix=".duckdb")
    create_database(path)
    con = duckdb.connect(path)
    con.execute("""
        INSERT INTO coefficients VALUES ('test_drag', 0.002, 0.002, NULL, NULL, 'test')
    """)
    con.execute("""
        INSERT INTO rules VALUES (
            1, 'test_military_drag', 'cross_domain',
            'Military', 'spending_gdp_ratio', NULL, NULL,
            'Economy', 'gdp', 'linear_drag',
            0.02, '>', 'test_drag', 0, 365, NULL, NULL, NULL,
            'same_entity', 100, TRUE, 'test rule'
        )
    """)
    con.close()
    return path


def test_engine_processes_continuous_rule():
    db_path = _make_test_db_with_rule()
    try:
        engine = RuleEngine(db_path)
        ws = WorldState()
        eid = ws.create_entity(
            Economy(gdp=10e12, inflation=0.03, unemployment=0.04,
                    trade_balance=0, debt_to_gdp=0.5),
            Military(strength=0.5, readiness=0.7, spending_gdp_ratio=0.05,
                     active_conflicts=0, nuclear_capable=False),
        )
        old_gdp = ws.get_component(eid, Economy).gdp
        changes = engine.process_continuous_rules(ws, dt=1.0, current_time=1.0)
        new_gdp = ws.get_component(eid, Economy).gdp
        assert new_gdp < old_gdp  # military drag reduced GDP
        assert len(changes) > 0
        assert changes[0].trigger == "rule:test_military_drag"
        engine.close()
    finally:
        os.unlink(db_path)


def test_engine_skips_disabled_rules():
    path = tempfile.mktemp(suffix=".duckdb")
    create_database(path)
    con = duckdb.connect(path)
    con.execute("INSERT INTO coefficients VALUES ('c', 0.1, 0.1, NULL, NULL, '')")
    con.execute("""
        INSERT INTO rules VALUES (
            1, 'disabled_rule', 'cross_domain',
            'Economy', 'gdp', NULL, NULL,
            'Economy', 'gdp', 'self_growth',
            0, '>', 'c', 0.5, 365, NULL, NULL, NULL,
            'same_entity', 100, FALSE, 'disabled'
        )
    """)
    con.close()
    try:
        engine = RuleEngine(path)
        ws = WorldState()
        ws.create_entity(Economy(gdp=10e12, inflation=0.03, unemployment=0.04,
                                  trade_balance=0, debt_to_gdp=0.5))
        changes = engine.process_continuous_rules(ws, dt=1.0, current_time=1.0)
        assert len(changes) == 0  # rule is disabled
        engine.close()
    finally:
        os.unlink(path)


def test_engine_event_rule():
    path = tempfile.mktemp(suffix=".duckdb")
    create_database(path)
    con = duckdb.connect(path)
    con.execute("""
        INSERT INTO event_rules VALUES (
            1, 'test_event', 'Economy', 'gdp', 'shock_multiply',
            NULL, -0.05, 'source_only', NULL, NULL, NULL, NULL, TRUE, 'test'
        )
    """)
    con.close()
    try:
        engine = RuleEngine(path)
        ws = WorldState()
        eid = ws.create_entity(Economy(gdp=10e12, inflation=0.03, unemployment=0.04,
                                        trade_balance=0, debt_to_gdp=0.5))
        from aisim.engine.event_bus import SimEvent
        event = SimEvent(time=1.0, priority=1, event_type="test_event",
                         source=eid, target=None, payload={}, caused_by=[])
        changes = engine.process_event(event, ws)
        assert len(changes) == 1
        assert ws.get_component(eid, Economy).gdp < 10e12
        engine.close()
    finally:
        os.unlink(path)


def test_engine_threshold_rule():
    path = tempfile.mktemp(suffix=".duckdb")
    create_database(path)
    con = duckdb.connect(path)
    con.execute("""
        INSERT INTO threshold_rules VALUES (
            1, 'test_threshold', 'Social', 'unrest_level', '>', 0.7,
            NULL, NULL, NULL, NULL, 'AND', 'protest', 30, TRUE, 'test'
        )
    """)
    con.close()
    try:
        engine = RuleEngine(path)
        ws = WorldState()
        eid = ws.create_entity(Social(stability_index=0.3, public_trust=0.2,
                                       inequality_gini=0.4, unrest_level=0.8))
        events = engine.check_thresholds(ws, current_time=1.0)
        assert len(events) == 1
        assert events[0].event_type == "protest"
        engine.close()
    finally:
        os.unlink(path)


def test_populated_database_loads():
    """Verify the populated database loads in the RuleEngine without errors."""
    db_path = "data/simulation.duckdb"
    if not os.path.exists(db_path):
        return  # skip if not populated
    engine = RuleEngine(db_path)
    # All rules are disabled, so no validation errors on missing coefficients
    assert len(engine._rules) == 0  # all disabled
    assert len(engine._event_rules) == 0  # all disabled
    engine.close()


def test_rules_engine_zero_behavior_change():
    """All rules disabled = simulation runs without errors."""
    from aisim.api import run
    r = run("scenarios/baseline.yaml", ticks=30)
    usa_gdp = r.entity("usa").field("economy.gdp")
    assert usa_gdp is not None
    assert usa_gdp > 0


def test_single_rule_enabled_fires():
    """Enabling one rule produces StateChanges with rule: trigger."""
    db_path = "data/simulation.duckdb"
    if not os.path.exists(db_path):
        return
    import duckdb
    con = duckdb.connect(db_path)
    con.execute("UPDATE rules SET enabled = TRUE WHERE name = 'unrest_natural_decay'")
    con.close()
    try:
        from aisim.world import World
        world = World.from_scenario("scenarios/baseline.yaml")
        world.quiet = True
        world.scenario.duration_ticks = 30
        world.run()
        recent = world.provenance.query_recent(n=500)
        rule_changes = [c for c in recent if c.trigger and "rule:" in c.trigger]
        assert len(rule_changes) > 0, "Expected rule-triggered state changes"
    finally:
        # Close the world's rule engine read-only connection before re-opening write
        if 'world' in dir() and world.rule_engine is not None:
            world.rule_engine.close()
        con = duckdb.connect(db_path)
        con.execute("UPDATE rules SET enabled = FALSE WHERE name = 'unrest_natural_decay'")
        con.close()


def test_engine_aggregate_clamp():
    """Rules that push GDP beyond 1% per tick get clamped."""
    path = tempfile.mktemp(suffix=".duckdb")
    create_database(path)
    con = duckdb.connect(path)
    con.execute("INSERT INTO coefficients VALUES ('huge', 1.0, 1.0, NULL, NULL, '')")
    con.execute("""
        INSERT INTO rules VALUES (
            1, 'huge_drag', 'cross_domain',
            'Military', 'spending_gdp_ratio', NULL, NULL,
            'Economy', 'gdp', 'linear_drag',
            0.0, '>', 'huge', 0, 365, NULL, NULL, NULL,
            'same_entity', 100, TRUE, 'absurd drag'
        )
    """)
    con.close()
    try:
        engine = RuleEngine(path)
        ws = WorldState()
        eid = ws.create_entity(
            Economy(gdp=10e12, inflation=0.03, unemployment=0.04,
                    trade_balance=0, debt_to_gdp=0.5),
            Military(strength=0.5, readiness=0.7, spending_gdp_ratio=0.5,
                     active_conflicts=0, nuclear_capable=False),
        )
        engine.process_continuous_rules(ws, dt=1.0, current_time=1.0)
        new_gdp = ws.get_component(eid, Economy).gdp
        # GDP should not drop more than 1% in one tick
        assert new_gdp >= 10e12 * 0.99 - 1  # allowing float rounding
        engine.close()
    finally:
        os.unlink(path)
