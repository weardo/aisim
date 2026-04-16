from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.social import Social
from aisim.domains.social import SocialDomain


def _make_world():
    ws = WorldState()
    # Stable nation: low unemployment, low inflation, no conflicts
    stable = ws.create_entity(
        Economy(gdp=1e12, inflation=0.02, unemployment=0.04,
                trade_balance=0.0, debt_to_gdp=0.5),
        Military(strength=0.7, readiness=0.7, spending_gdp_ratio=0.02,
                 active_conflicts=0, nuclear_capable=False),
        Social(stability_index=0.85, public_trust=0.55, inequality_gini=0.30, unrest_level=0.05),
    )
    # Unstable nation: high unemployment, high inequality, conflict
    unstable = ws.create_entity(
        Economy(gdp=200e9, inflation=0.15, unemployment=0.20,
                trade_balance=-5e9, debt_to_gdp=0.8),
        Military(strength=0.4, readiness=0.5, spending_gdp_ratio=0.04,
                 active_conflicts=1, nuclear_capable=False),
        Social(stability_index=0.50, public_trust=0.30, inequality_gini=0.50, unrest_level=0.30),
    )
    return ws, stable, unstable


def test_social_properties():
    d = SocialDomain()
    assert d.name == "social"
    assert d.heartbeat_interval == 14.0
    assert Social in d.owns
    assert Economy in d.reads
    assert Military in d.reads
    assert "protest" in d.event_types
    assert "social_reform" in d.event_types
    assert "crackdown" in d.event_types


def test_unrest_from_unemployment():
    ws, _, unstable = _make_world()
    d = SocialDomain()
    graph = _make_graph()
    social = ws.get_component(unstable, Social)
    old_unrest = social.unrest_level
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_unrest = ws.get_component(unstable, Social).unrest_level
    # High unemployment (20%) and high gini (0.50) and war should push unrest up
    # Net: +unemployment effect +inequality effect +war effect -natural decay
    assert new_unrest > old_unrest


def test_stability_erosion():
    ws, _, unstable = _make_world()
    d = SocialDomain()
    graph = _make_graph()
    old_stability = ws.get_component(unstable, Social).stability_index
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_stability = ws.get_component(unstable, Social).stability_index
    # Unrest > 0 should erode stability
    assert new_stability < old_stability


def test_protest_handling():
    ws, stable, _ = _make_world()
    d = SocialDomain()
    event = SimEvent(
        time=0.0, priority=1, event_type="protest",
        source=stable, target=None,
        payload={}, caused_by=[],
    )
    social = ws.get_component(stable, Social)
    old_unrest = social.unrest_level
    old_trust = social.public_trust
    changes = d.handle_event(event, ws)
    assert social.unrest_level == old_unrest + 0.1
    assert social.public_trust == old_trust - 0.05
    assert len(changes) == 2


def test_threshold_check_protest_event():
    ws = WorldState()
    # Entity with unrest above threshold
    eid = ws.create_entity(
        Social(stability_index=0.50, public_trust=0.30, inequality_gini=0.40, unrest_level=0.75),
    )
    d = SocialDomain()
    events = d.check_thresholds(ws)
    event_types = [e.event_type for e in events]
    assert "protest" in event_types
    # Entity with stability below threshold
    ws2 = WorldState()
    eid2 = ws2.create_entity(
        Social(stability_index=0.15, public_trust=0.20, inequality_gini=0.40, unrest_level=0.30),
    )
    events2 = d.check_thresholds(ws2)
    event_types2 = [e.event_type for e in events2]
    assert "social_crisis" in event_types2
