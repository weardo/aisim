from __future__ import annotations

import tempfile

from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.behavior import BehaviorProfile
from aisim.domains.geopolitics import GeopoliticsDomain


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))


def _make_world():
    ws = WorldState()
    graph = _make_graph()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
        BehaviorProfile(aggression=0.5, risk_tolerance=0.6,
                        cooperation_bias=0.6, economic_priority=0.5),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
        BehaviorProfile(aggression=0.65, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.4),
    )
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    # russia has tension 0.5 toward usa (was Diplomacy(diplomatic_tension={usa: 0.5}))
    graph.set_tension(russia, usa, 0.5)
    return ws, graph, usa, russia


def test_geopolitics_properties():
    domain = GeopoliticsDomain()
    assert domain.name == "geopolitics"
    assert domain.heartbeat_interval == 7.0
    assert domain.owns == []


def test_handle_sanction_updates_diplomacy():
    ws, graph, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"}, caused_by=[],
    )
    changes = domain.handle_event(event, ws, graph=graph)
    assert len(changes) > 0
    # Tension is set on target (russia) toward source (usa)
    assert graph.get_tension(russia, usa) > 0.5
    # SANCTIONS edge goes from source (usa) to target (russia)
    assert graph.has_edge("SANCTIONS", usa, russia)


def test_update_continuous_decays_tension():
    ws, graph, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    # Set high tension on russia toward usa
    graph.set_tension(russia, usa, 0.9)
    old_tension = graph.get_tension(russia, usa)
    domain.update_continuous(ws, dt=7.0, graph=graph)
    assert graph.get_tension(russia, usa) < old_tension
