from __future__ import annotations

import tempfile

from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.behavior import BehaviorProfile
from aisim.domains.military import MilitaryDomain


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))


def _make_world():
    ws = WorldState()
    graph = _make_graph()
    usa = ws.create_entity(
        Economy(gdp=28.78e12, inflation=0.029, unemployment=0.039,
                trade_balance=-1.07e12, debt_to_gdp=1.22),
        Military(strength=0.95, readiness=0.90, spending_gdp_ratio=0.034,
                 active_conflicts=0, nuclear_capable=True),
        BehaviorProfile(aggression=0.5, risk_tolerance=0.6,
                        cooperation_bias=0.6, economic_priority=0.5),
    )
    russia = ws.create_entity(
        Economy(gdp=2.17e12, inflation=0.085, unemployment=0.029,
                trade_balance=1.36e11, debt_to_gdp=0.21),
        Military(strength=0.78, readiness=0.65, spending_gdp_ratio=0.058,
                 active_conflicts=1, nuclear_capable=True),
        BehaviorProfile(aggression=0.78, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.4),
    )
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    # russia has tension 0.7 toward usa (was Diplomacy(diplomatic_tension={usa: 0.7}))
    graph.set_tension(russia, usa, 0.7)
    return ws, graph, usa, russia


def test_military_properties():
    d = MilitaryDomain()
    assert d.name == "military"
    assert d.heartbeat_interval == 7.0
    assert Military in d.owns


def test_handle_war_declared():
    ws, graph, usa, russia = _make_world()
    d = MilitaryDomain()
    event = SimEvent(time=10.0, priority=0, event_type="war_declared",
                     source=usa, target=russia, payload={}, caused_by=[])
    changes = d.handle_event(event, ws)
    assert len(changes) > 0
    usa_mil = ws.get_component(usa, Military)
    russia_mil = ws.get_component(russia, Military)
    assert usa_mil.active_conflicts == 1
    assert russia_mil.active_conflicts == 2  # was 1, now 2


def test_handle_ceasefire():
    ws, graph, usa, russia = _make_world()
    d = MilitaryDomain()
    russia_mil = ws.get_component(russia, Military)
    assert russia_mil.active_conflicts == 1
    event = SimEvent(time=50.0, priority=1, event_type="ceasefire",
                     source=usa, target=russia, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert russia_mil.active_conflicts == 0


def test_attrition_during_conflict():
    ws, graph, usa, russia = _make_world()
    d = MilitaryDomain()
    russia_mil = ws.get_component(russia, Military)
    old_strength = russia_mil.strength
    d.update_continuous(ws, dt=7.0, graph=graph)
    assert russia_mil.strength < old_strength  # Russia has active_conflicts=1


def test_readiness_stable_during_conflict():
    ws, graph, usa, russia = _make_world()
    d = MilitaryDomain()
    usa_mil = ws.get_component(usa, Military)
    old_readiness = usa_mil.readiness
    d.update_continuous(ws, dt=7.0, graph=graph)
    # USA has 0 conflicts but readiness > 0.3, so it decays
    assert usa_mil.readiness < old_readiness


def test_threshold_buildup_on_high_tension():
    ws, graph, usa, russia = _make_world()
    d = MilitaryDomain()
    # Set very high tension for Russia toward USA
    graph.set_tension(russia, usa, 0.9)
    # Russia has aggression=0.78 > 0.6 and readiness=0.65 > 0.5
    events = d.check_thresholds(ws, graph=graph)
    buildup_events = [e for e in events if e.event_type == "military_buildup"]
    assert len(buildup_events) > 0
    assert buildup_events[0].source == russia
