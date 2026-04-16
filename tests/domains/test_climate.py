from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.economy import Economy
from aisim.components.energy import Energy
from aisim.components.climate import Climate
from aisim.domains.climate import ClimateDomain


def _make_world():
    ws = WorldState()
    # USA: large emitter, moderate green policy
    usa = ws.create_entity(
        Economy(gdp=28780e9, inflation=0.029, unemployment=0.039,
                trade_balance=-1066e9, debt_to_gdp=1.22),
        Energy(oil_production=12800000, oil_reserves=36500000000,
               renewable_share=0.21, energy_independence=0.95, energy_price_index=1.0),
        Climate(co2_emissions=5000000000, temperature_anomaly=1.2,
                disaster_risk=0.25, green_policy_score=0.45),
    )
    # Sweden: low emitter, strong green policy
    sweden = ws.create_entity(
        Economy(gdp=590e9, inflation=0.023, unemployment=0.083,
                trade_balance=33e9, debt_to_gdp=0.35),
        Energy(oil_production=0, oil_reserves=0,
               renewable_share=0.69, energy_independence=0.78, energy_price_index=0.95),
        Climate(co2_emissions=45000000, temperature_anomaly=1.2,
                disaster_risk=0.15, green_policy_score=0.90),
    )
    return ws, usa, sweden


def test_climate_domain_properties():
    d = ClimateDomain()
    assert d.name == "climate"
    assert d.heartbeat_interval == 90.0
    assert Climate in d.owns
    assert Economy in d.reads
    assert "natural_disaster" in d.event_types
    assert "climate_agreement" in d.event_types


def test_emissions_grow_with_gdp():
    ws, usa, _ = _make_world()
    d = ClimateDomain()
    graph = _make_graph()
    old_emissions = ws.get_component(usa, Climate).co2_emissions
    d.update_continuous(ws, dt=90.0, graph=graph)
    new_emissions = ws.get_component(usa, Climate).co2_emissions
    # Net effect: GDP growth increases emissions, green policy reduces; with green_policy=0.45
    # growth term: +0.02 * 0.5 = +0.01 per 90 days; reduction: -0.45 * 0.001 per 90 days
    # Net positive growth since 0.01 > 0.00045
    assert new_emissions > old_emissions


def test_green_policy_reduces_emissions_more_than_baseline():
    ws, usa, sweden = _make_world()
    d = ClimateDomain()
    graph = _make_graph()
    # Run for longer to see difference
    old_usa = ws.get_component(usa, Climate).co2_emissions
    old_sweden = ws.get_component(sweden, Climate).co2_emissions
    d.update_continuous(ws, dt=90.0, graph=graph)
    usa_ratio = ws.get_component(usa, Climate).co2_emissions / old_usa
    sweden_ratio = ws.get_component(sweden, Climate).co2_emissions / old_sweden
    # Sweden with higher green policy should grow proportionally less
    assert sweden_ratio <= usa_ratio


def test_disaster_risk_increases_with_temperature():
    ws, usa, _ = _make_world()
    d = ClimateDomain()
    graph = _make_graph()
    old_risk = ws.get_component(usa, Climate).disaster_risk
    d.update_continuous(ws, dt=90.0, graph=graph)
    new_risk = ws.get_component(usa, Climate).disaster_risk
    assert new_risk > old_risk


def test_climate_agreement_boosts_green_policy():
    ws, usa, _ = _make_world()
    d = ClimateDomain()
    old_score = ws.get_component(usa, Climate).green_policy_score
    event = SimEvent(time=10.0, priority=1, event_type="climate_agreement",
                     source=usa, target=None, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert ws.get_component(usa, Climate).green_policy_score > old_score


def test_natural_disaster_threshold_emits_event():
    ws, usa, _ = _make_world()
    d = ClimateDomain()
    # Set disaster risk above threshold
    ws.get_component(usa, Climate).disaster_risk = 0.75
    events = d.check_thresholds(ws)
    disaster_events = [e for e in events if e.event_type == "natural_disaster"]
    assert len(disaster_events) > 0
    assert disaster_events[0].source == usa
