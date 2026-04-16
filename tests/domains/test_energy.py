from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.energy import Energy


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.domains.energy import EnergyDomain


def _make_world():
    ws = WorldState()
    # Saudi Arabia: major oil producer, high independence
    saudi = ws.create_entity(
        Economy(gdp=1090e9, inflation=0.016, unemployment=0.063,
                trade_balance=140e9, debt_to_gdp=0.27),
        Military(strength=0.55, readiness=0.70, spending_gdp_ratio=0.06,
                 active_conflicts=0, nuclear_capable=False),
        Energy(oil_production=10800000, oil_reserves=258000000000,
               renewable_share=0.02, energy_independence=1.0, energy_price_index=0.65),
    )
    # Japan: low energy independence, high price sensitivity
    japan = ws.create_entity(
        Economy(gdp=4210e9, inflation=0.026, unemployment=0.025,
                trade_balance=-68e9, debt_to_gdp=2.55),
        Military(strength=0.55, readiness=0.75, spending_gdp_ratio=0.01,
                 active_conflicts=0, nuclear_capable=False),
        Energy(oil_production=5000, oil_reserves=44000000,
               renewable_share=0.22, energy_independence=0.08, energy_price_index=1.35),
    )
    return ws, saudi, japan


def test_energy_domain_properties():
    d = EnergyDomain()
    assert d.name == "energy"
    assert d.heartbeat_interval == 7.0
    assert Energy in d.owns
    assert Economy in d.reads
    assert "oil_embargo" in d.event_types
    assert "energy_crisis" in d.event_types


def test_oil_reserves_deplete():
    ws, saudi, _ = _make_world()
    d = EnergyDomain()
    graph = _make_graph()
    old_reserves = ws.get_component(saudi, Energy).oil_reserves
    d.update_continuous(ws, dt=1.0, graph=graph)
    new_reserves = ws.get_component(saudi, Energy).oil_reserves
    assert new_reserves < old_reserves


def test_renewable_share_grows():
    ws, saudi, _ = _make_world()
    d = EnergyDomain()
    graph = _make_graph()
    old_share = ws.get_component(saudi, Energy).renewable_share
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_share = ws.get_component(saudi, Energy).renewable_share
    assert new_share > old_share


def test_oil_embargo_raises_target_price():
    ws, saudi, japan = _make_world()
    d = EnergyDomain()
    old_price = ws.get_component(japan, Energy).energy_price_index
    event = SimEvent(time=10.0, priority=1, event_type="oil_embargo",
                     source=saudi, target=japan, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert ws.get_component(japan, Energy).energy_price_index > old_price


def test_oil_embargo_reduces_source_production():
    ws, saudi, japan = _make_world()
    d = EnergyDomain()
    old_prod = ws.get_component(saudi, Energy).oil_production
    event = SimEvent(time=10.0, priority=1, event_type="oil_embargo",
                     source=saudi, target=japan, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert ws.get_component(saudi, Energy).oil_production < old_prod


def test_energy_crisis_threshold():
    ws, _, japan = _make_world()
    d = EnergyDomain()
    # Set japan price very high to trigger crisis
    ws.get_component(japan, Energy).energy_price_index = 3.5
    events = d.check_thresholds(ws)
    crisis_events = [e for e in events if e.event_type == "energy_crisis"]
    assert len(crisis_events) > 0
    assert crisis_events[0].source == japan
