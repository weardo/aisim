from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.domains.geopolitics import GeopoliticsDomain


def _make_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
        Diplomacy(diplomatic_tension={}),
        BehaviorProfile(aggression=0.5, risk_tolerance=0.6,
                        cooperation_bias=0.6, economic_priority=0.5),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
        Diplomacy(diplomatic_tension={usa: 0.5}),
        BehaviorProfile(aggression=0.65, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.4),
    )
    return ws, usa, russia


def test_geopolitics_properties():
    domain = GeopoliticsDomain()
    assert domain.name == "geopolitics"
    assert domain.heartbeat_interval == 7.0
    assert Diplomacy in domain.owns


def test_handle_sanction_updates_diplomacy():
    ws, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    diplo = ws.get_component(russia, Diplomacy)
    assert diplo.diplomatic_tension.get(usa, 0) > 0.5
    assert usa in diplo.sanctions_received


def test_update_continuous_decays_tension():
    ws, usa, russia = _make_world()
    domain = GeopoliticsDomain()
    graph = DependencyGraph()
    diplo = ws.get_component(russia, Diplomacy)
    diplo.diplomatic_tension[usa] = 0.9
    domain.update_continuous(ws, dt=7.0, graph=graph)
    assert diplo.diplomatic_tension[usa] < 0.9
