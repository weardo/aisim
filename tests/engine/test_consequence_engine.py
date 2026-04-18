from __future__ import annotations

import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.domains.economics import EconomicsDomain
from aisim.engine.consequence_engine import ConsequenceEngine
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore


@pytest.fixture
def setup():
    ws = WorldState()
    usa = ws.create_entity(Economy(
        gdp=25e12, inflation=0.03, unemployment=0.04,
        trade_balance=-500e9, debt_to_gdp=1.2,
    ))
    russia = ws.create_entity(Economy(
        gdp=1.9e12, inflation=0.06, unemployment=0.05,
        trade_balance=100e9, debt_to_gdp=0.2,
    ))
    china = ws.create_entity(Economy(
        gdp=18e12, inflation=0.02, unemployment=0.03,
        trade_balance=600e9, debt_to_gdp=0.7,
    ))
    graph = GraphStore.create_temp(prefix="aisim_cons_test_")
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    graph.add_entity(china, "china", "nation")
    # russia -> china so that a cascade from origin=russia reaches china.
    graph.add_edge("TRADES_WITH", russia, china, {
        "volume": 100e9, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    return ws, graph, usa, russia, china


def test_consequence_engine_produces_cascade_effects(setup):
    ws, graph, usa, russia, china = setup
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    assert cmap.event_type == "sanction_imposed"
    affected_names = {c.entity_name for c in cmap.consequences}
    assert "china" in affected_names
    # AFFECTS edges must be persisted
    result = graph._conn.execute(
        "MATCH (e:Event {event_id: $eid})-[a:AFFECTS]->(x:Entity) "
        "RETURN x.name, a.hop_depth, a.component, a.field",
        {"eid": ev_id},
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    names = {r[0] for r in rows}
    assert "china" in names


def test_consequence_engine_empty_cascade_returns_empty_map(setup):
    """No edges out of the target -> no cascade consequences."""
    ws, graph, usa, russia, china = setup
    graph.remove_edge("TRADES_WITH", russia, china)
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    assert cmap.consequences == []


def test_consequence_engine_cycle_collision_stronger_wins(setup):
    """Two paths to the same (entity, attr) -- larger magnitude survives."""
    ws, graph, usa, russia, china = setup
    graph.add_edge("TRADES_WITH", russia, usa, {
        "volume": 50e9, "tariff_rate": 0.0, "dependency_score": 0.2,
        "weight": 0.2, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    graph.add_edge("TRADES_WITH", usa, china, {
        "volume": 400e9, "tariff_rate": 0.0, "dependency_score": 0.5,
        "weight": 0.5, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    # China has at most one Consequence per (component, field) -- the
    # stronger of the two paths' effects.
    china_gdp = [c for c in cmap.consequences
                 if c.entity_name == "china"
                 and c.component == "Economy" and c.field == "gdp"]
    assert len(china_gdp) == 1


def test_affects_writes_paired_prediction_nodes():
    """Every AFFECTS edge from the cascade should have a matching
    Prediction node with matching (target_eid, component, field)."""
    from aisim.engine.consequence_engine import ConsequenceEngine
    from aisim.engine.graph_store import GraphStore
    from aisim.engine.event_bus import SimEvent

    g = GraphStore.create_temp(prefix="aisim_ce_pred_")
    try:
        g.add_entity(0, "A", "country")
        g.add_entity(1, "B", "country")
        g.add_edge("TRADES_WITH", 0, 1, {
            "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.5,
            "weight": 0.5, "transfer_fn": "linear", "sectors": "",
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="heavy",
            source_eid=0, target_eid=1, origin="scenario", payload="{}",
        )
        event = SimEvent(
            time=10.0, priority=1, event_type="sanction_imposed",
            source=0, target=1, payload={"severity": "heavy"},
            caused_by=[], origin="scenario",
        )
        event.event_id = event_id

        from aisim.domains.geopolitics import GeopoliticsDomain
        engine = ConsequenceEngine(
            domains=[GeopoliticsDomain()],
            entity_name_lookup=lambda eid: ["A", "B"][eid],
            min_weight=1e-10, max_depth=2, confidence_floor=0.0,
        )
        engine.cascade(event, graph=g)

        n_affects = int(g._conn.execute(
            "MATCH ()-[r:AFFECTS]->() RETURN COUNT(r)"
        ).get_next()[0])
        n_predictions = int(g._conn.execute(
            "MATCH (p:Prediction) RETURN COUNT(p)"
        ).get_next()[0])
        assert n_predictions == n_affects, (
            f"predictions ({n_predictions}) != AFFECTS ({n_affects})"
        )
        # Verify pending_until_tick was computed
        result = g._conn.execute(
            "MATCH (p:Prediction) RETURN p.pending_until_tick LIMIT 1"
        )
        assert result.has_next()
        t = float(result.get_next()[0])
        assert t > 10.0   # past the creation tick
    finally:
        g.close()


def test_consequence_engine_ignores_allied_with_when_no_domain_handles_it(setup):
    """ALLIED_WITH edges are not traversed for MVP (no domain handles
    them yet), so cascade stays fast on alliance-heavy graphs."""
    ws, graph, usa, russia, china = setup
    # Add a dense alliance network
    graph.add_edge("ALLIED_WITH", russia, china, {
        "alliance_type": "political", "strength": 0.9, "binding": True,
        "weight": 0.9, "created_tick": 0.0, "updated_tick": 0.0,
    })
    graph.add_edge("ALLIED_WITH", china, usa, {
        "alliance_type": "political", "strength": 0.9, "binding": True,
        "weight": 0.9, "created_tick": 0.0, "updated_tick": 0.0,
    })
    # Also: keep the TRADES_WITH russia->china from the fixture
    name_of = {usa: "usa", russia: "russia", china: "china"}
    engine = ConsequenceEngine(
        domains=[EconomicsDomain()],
        entity_name_lookup=lambda eid: name_of.get(eid, "?"),
        max_depth=3, min_weight=0.05,
    )
    ev_id = graph.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=usa, target_eid=russia, origin="scenario", payload="{}",
    )
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario", event_id=ev_id,
    )
    cmap = engine.process(event=event, graph=graph, world=ws)
    # China should appear only via the TRADES_WITH path (depth 1).
    # The ALLIED_WITH→ALLIED_WITH path (depth 2) must NOT contribute
    # because economics doesn't care about ALLIED_WITH.
    china_consequences = [c for c in cmap.consequences
                          if c.entity_name == "china"]
    # Since collision-resolution picks the strongest, and only TRADES_WITH
    # produces an Economy.gdp effect, there's exactly one Consequence.
    assert len(china_consequences) == 1
    assert china_consequences[0].hop_depth == 1


def test_confidence_weighted_by_path_signature_accuracy():
    """Predictions on a path signature with 90% historical accuracy should
    have higher weighted confidence than predictions on one with 20% accuracy."""
    import duckdb
    from aisim.engine.consequence_engine import ConsequenceEngine

    duck = duckdb.connect(":memory:")
    duck.execute("""
        CREATE TABLE path_signature_counts (
            path_signature VARCHAR PRIMARY KEY,
            confirmed INT DEFAULT 0, missed INT DEFAULT 0
        )
    """)
    duck.execute(
        "INSERT INTO path_signature_counts VALUES "
        "('SANCTIONS_HIGH', 90, 10), ('SANCTIONS_LOW', 20, 80)"
    )
    duck.execute("""
        CREATE TABLE edge_type_counts (
            edge_type VARCHAR PRIMARY KEY,
            confirmed INT DEFAULT 0, missed INT DEFAULT 0
        )
    """)

    engine = ConsequenceEngine(
        domains=[],
        entity_name_lookup=lambda eid: "X",
        min_weight=1e-10, max_depth=1, confidence_floor=0.0,
        accuracy_db=duck,
    )
    high = engine._weight_confidence(base=0.5, path_signature="SANCTIONS_HIGH")
    low = engine._weight_confidence(base=0.5, path_signature="SANCTIONS_LOW")
    assert high > low
    # high is ~0.5 * 0.9 = 0.45; low is ~0.5 * 0.2 = 0.1
    assert abs(high - 0.45) < 0.05
    assert abs(low - 0.1) < 0.05


def test_confidence_weighting_no_db_is_noop():
    from aisim.engine.consequence_engine import ConsequenceEngine
    engine = ConsequenceEngine(
        domains=[],
        entity_name_lookup=lambda eid: "X",
        min_weight=1e-10, max_depth=1, confidence_floor=0.0,
    )
    # No accuracy_db kwarg — should return base unchanged
    w = engine._weight_confidence(base=0.5, path_signature="ANY")
    assert w == 0.5


def test_confidence_weighting_sparse_signature_falls_through():
    """A signature with <10 samples should fall back to the edge-type level."""
    import duckdb
    from aisim.engine.consequence_engine import ConsequenceEngine
    duck = duckdb.connect(":memory:")
    duck.execute("""
        CREATE TABLE path_signature_counts (
            path_signature VARCHAR PRIMARY KEY,
            confirmed INT DEFAULT 0, missed INT DEFAULT 0
        )
    """)
    # Sparse signature with 2 samples
    duck.execute(
        "INSERT INTO path_signature_counts VALUES "
        "('TRADES_WITH|SANCTIONS', 1, 1)"
    )
    duck.execute("""
        CREATE TABLE edge_type_counts (
            edge_type VARCHAR PRIMARY KEY,
            confirmed INT DEFAULT 0, missed INT DEFAULT 0
        )
    """)
    duck.execute(
        "INSERT INTO edge_type_counts VALUES ('TRADES_WITH', 80, 20)"
    )
    engine = ConsequenceEngine(
        domains=[],
        entity_name_lookup=lambda eid: "X",
        min_weight=1e-10, max_depth=1, confidence_floor=0.0,
        accuracy_db=duck,
    )
    # Signature has <10 samples → fall back to edge_type (80% accuracy)
    w = engine._weight_confidence(
        base=0.5, path_signature="TRADES_WITH|SANCTIONS",
    )
    # Should be 0.5 * 0.8 = 0.4 (edge-type fallback)
    assert abs(w - 0.4) < 0.05
