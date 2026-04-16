from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.demographics import Demographics
from aisim.domains.demographics import DemographicsDomain


def _make_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=28.78e12, inflation=0.029, unemployment=0.039,
                trade_balance=-1.07e12, debt_to_gdp=1.22),
        Military(strength=0.95, readiness=0.90, spending_gdp_ratio=0.034,
                 active_conflicts=0, nuclear_capable=True),
        Demographics(population=334e6, growth_rate=0.005, median_age=38.5, urbanization=0.83),
    )
    nigeria = ws.create_entity(
        Economy(gdp=391e9, inflation=0.282, unemployment=0.053,
                trade_balance=-5e9, debt_to_gdp=0.38),
        Military(strength=0.25, readiness=0.40, spending_gdp_ratio=0.006,
                 active_conflicts=0, nuclear_capable=False),
        Demographics(population=224e6, growth_rate=0.024, median_age=18.1, urbanization=0.54),
    )
    warzone = ws.create_entity(
        Economy(gdp=100e9, inflation=0.10, unemployment=0.15,
                trade_balance=-10e9, debt_to_gdp=0.5),
        Military(strength=0.5, readiness=0.6, spending_gdp_ratio=0.05,
                 active_conflicts=2, nuclear_capable=False),
        Demographics(population=50e6, growth_rate=0.01, median_age=25.0, urbanization=0.45),
    )
    return ws, usa, nigeria, warzone


def test_demographics_properties():
    d = DemographicsDomain()
    assert d.name == "demographics"
    assert d.heartbeat_interval == 30.0
    assert Demographics in d.owns


def test_population_grows():
    ws, usa, nigeria, _ = _make_world()
    d = DemographicsDomain()
    graph = _make_graph()
    old_pop = ws.get_component(usa, Demographics).population
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_pop = ws.get_component(usa, Demographics).population
    assert new_pop > old_pop  # positive growth rate


def test_population_loss_during_war():
    ws, _, _, warzone = _make_world()
    d = DemographicsDomain()
    graph = _make_graph()
    old_pop = ws.get_component(warzone, Demographics).population
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_pop = ws.get_component(warzone, Demographics).population
    # War attrition should partially offset growth
    # With 2 active conflicts and growth_rate=0.01, war loss should be noticeable
    natural_growth = old_pop * (0.01 / 365.0) * 30.0
    actual_growth = new_pop - old_pop
    assert actual_growth < natural_growth  # war reduced growth


def test_urbanization_increases_for_developing():
    ws, _, nigeria, _ = _make_world()
    d = DemographicsDomain()
    graph = _make_graph()
    old_urb = ws.get_component(nigeria, Demographics).urbanization
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_urb = ws.get_component(nigeria, Demographics).urbanization
    assert new_urb > old_urb  # urbanization < 0.8, should increase


def test_urbanization_stable_for_developed():
    ws, usa, _, _ = _make_world()
    d = DemographicsDomain()
    graph = _make_graph()
    old_urb = ws.get_component(usa, Demographics).urbanization
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_urb = ws.get_component(usa, Demographics).urbanization
    assert new_urb == old_urb  # urbanization >= 0.8, stable
