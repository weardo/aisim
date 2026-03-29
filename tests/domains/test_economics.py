from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph import DependencyGraph
from aisim.components.economy import Economy
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain


def _make_world_with_two_nations():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
    )
    trade = ws.create_entity(
        TradeRelationship(parties=[usa, russia], volume=30e9,
                          tariff_rate=0.05, dependency_score=0.01),
    )
    return ws, usa, russia, trade


def test_economics_domain_properties():
    domain = EconomicsDomain()
    assert domain.name == "economics"
    assert domain.heartbeat_interval == 1.0
    assert Economy in domain.owns
    assert TradeRelationship in domain.owns


def test_handle_sanction_reduces_trade_volume():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy", "sectors": ["energy", "finance"]},
        caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    tr = ws.get_component(trade, TradeRelationship)
    assert tr.volume < 30e9  # heavy = 80% reduction


def test_sanction_also_reduces_trade_balance():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()
    initial_balance = ws.get_component(russia, Economy).trade_balance
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy"}, caused_by=[],
    )
    domain.handle_event(event, ws)
    final_balance = ws.get_component(russia, Economy).trade_balance
    assert final_balance < initial_balance


def test_update_continuous_changes_gdp():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()
    graph = DependencyGraph()
    graph.add_dependency(
        upstream=russia, downstream=usa, dep_type="trade_dependency",
        weight=0.01, component_read="Economy.trade_balance",
        component_write="Economy.gdp", transfer_function="proportional",
    )
    initial_gdp = ws.get_component(usa, Economy).gdp
    domain.update_continuous(ws, dt=1.0, graph=graph)
    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != initial_gdp


def test_check_thresholds_no_crisis():
    ws, usa, russia, trade = _make_world_with_two_nations()
    domain = EconomicsDomain()
    events = domain.check_thresholds(ws)
    assert events == []
