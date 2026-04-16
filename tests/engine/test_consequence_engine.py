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
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_cons_test_"))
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
