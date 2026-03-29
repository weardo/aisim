from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent, EventBus
from aisim.engine.graph import DependencyGraph
from aisim.engine.propagation import TickProcessor
from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.components.relationships import TradeRelationship
from aisim.domains.economics import EconomicsDomain


def _make_test_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                trade_balance=-500e9, debt_to_gdp=1.2),
    )
    russia = ws.create_entity(
        Economy(gdp=1.9e12, inflation=0.06, unemployment=0.05,
                trade_balance=100e9, debt_to_gdp=0.2),
    )
    ws.create_entity(
        TradeRelationship(parties=[usa, russia], volume=30e9,
                          tariff_rate=0.05, dependency_score=0.01),
    )
    graph = DependencyGraph()
    graph.add_dependency(upstream=russia, downstream=usa, dep_type="trade",
                         weight=0.01, component_read="Economy.trade_balance",
                         component_write="Economy.gdp", transfer_function="proportional")
    graph.add_dependency(upstream=usa, downstream=russia, dep_type="trade",
                         weight=0.05, component_read="Economy.trade_balance",
                         component_write="Economy.gdp", transfer_function="proportional")
    bus = EventBus()
    domain = EconomicsDomain()
    return ws, graph, bus, domain, usa, russia


def test_tick_processor_processes_event():
    ws, graph, bus, domain, usa, russia = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])
    event = SimEvent(time=30.0, priority=1, event_type="sanction_imposed",
                     source=usa, target=russia, payload={"severity": "heavy"}, caused_by=[])
    changes = proc.process_tick(event, current_time=30.0)
    assert len(changes) > 0
    trade_changes = [c for c in changes if c.component == "TradeRelationship"]
    assert len(trade_changes) > 0


def test_tick_processor_runs_continuous_phase():
    ws, graph, bus, domain, usa, russia = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])
    initial_gdp = ws.get_component(usa, Economy).gdp
    proc.process_heartbeat(domain, current_time=1.0, dt=1.0)
    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != initial_gdp


def test_bounds_enforcement_clamps_gdp():
    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=-1000, inflation=0.03, unemployment=0.04,
                trade_balance=0, debt_to_gdp=0.5),
    )
    proc = TickProcessor(world=ws, graph=DependencyGraph(), bus=EventBus(), domains=[])
    anomalies = proc.enforce_bounds(eid, Economy, ECONOMY_BOUNDS)
    econ = ws.get_component(eid, Economy)
    assert econ.gdp == 0
    assert len(anomalies) > 0
    assert anomalies[0].field == "gdp"
