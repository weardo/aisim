from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.economy import Economy
from aisim.components.finance import Finance
from aisim.domains.finance import FinanceDomain


def _make_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=28.78e12, inflation=0.029, unemployment=0.039,
                trade_balance=-1.07e12, debt_to_gdp=1.22),
        Finance(interest_rate=0.0525, exchange_rate_index=1.0,
                stock_market_index=1.0, foreign_reserves=245_000_000_000),
    )
    argentina = ws.create_entity(
        Economy(gdp=641e9, inflation=0.143, unemployment=0.065,
                trade_balance=-5e9, debt_to_gdp=0.89),
        Finance(interest_rate=0.40, exchange_rate_index=1.0,
                stock_market_index=0.45, foreign_reserves=28_000_000_000),
    )
    return ws, usa, argentina


def test_finance_properties():
    d = FinanceDomain()
    assert d.name == "finance"
    assert d.heartbeat_interval == 7.0
    assert Finance in d.owns
    assert "rate_hike" in d.event_types
    assert "rate_cut" in d.event_types
    assert "market_crash" in d.event_types
    assert "currency_crisis" in d.event_types


def test_stock_market_grows_with_positive_economy():
    ws, usa, _ = _make_world()
    d = FinanceDomain()
    graph = _make_graph()

    fin = ws.get_component(usa, Finance)
    old_smi = fin.stock_market_index
    d.update_continuous(ws, dt=7.0, graph=graph)
    assert fin.stock_market_index > old_smi


def test_interest_rate_adjusts_toward_target():
    ws = WorldState()
    # High inflation entity — rate should increase
    high_inflation = ws.create_entity(
        Economy(gdp=1e12, inflation=0.08, unemployment=0.05,
                trade_balance=0.0, debt_to_gdp=0.5),
        Finance(interest_rate=0.03, exchange_rate_index=1.0,
                stock_market_index=1.0, foreign_reserves=100_000_000_000),
    )
    d = FinanceDomain()
    graph = _make_graph()
    fin = ws.get_component(high_inflation, Finance)
    old_ir = fin.interest_rate
    d.update_continuous(ws, dt=30.0, graph=graph)
    # inflation=0.08 > 0.02, so pressure is upward
    assert fin.interest_rate > old_ir


def test_rate_hike_event():
    ws, usa, _ = _make_world()
    d = FinanceDomain()

    fin = ws.get_component(usa, Finance)
    old_ir = fin.interest_rate

    event = SimEvent(
        time=10.0, priority=1, event_type="rate_hike",
        source=usa, target=None, payload={"amount": 0.0025}, caused_by=[]
    )
    changes = d.handle_event(event, ws)

    assert fin.interest_rate > old_ir
    assert abs(fin.interest_rate - (old_ir + 0.0025)) < 1e-10
    assert len(changes) == 1


def test_rate_cut_event():
    ws, usa, _ = _make_world()
    d = FinanceDomain()

    fin = ws.get_component(usa, Finance)
    old_ir = fin.interest_rate

    event = SimEvent(
        time=10.0, priority=1, event_type="rate_cut",
        source=usa, target=None, payload={"amount": 0.0025}, caused_by=[]
    )
    changes = d.handle_event(event, ws)

    assert fin.interest_rate < old_ir
    assert abs(fin.interest_rate - (old_ir - 0.0025)) < 1e-10
    assert len(changes) == 1


def test_reserves_deplete_with_trade_deficit():
    ws, usa, _ = _make_world()
    d = FinanceDomain()
    graph = _make_graph()

    fin = ws.get_component(usa, Finance)
    old_fr = fin.foreign_reserves
    # USA has trade_balance = -1.07e12, so reserves should decrease
    d.update_continuous(ws, dt=30.0, graph=graph)
    assert fin.foreign_reserves < old_fr


def test_market_crash_threshold_emits_event():
    ws, _, argentina = _make_world()
    d = FinanceDomain()

    # Argentina's stock_market_index = 0.45 < 0.5, should trigger market_crash
    events = d.check_thresholds(ws)
    crash_events = [e for e in events if e.event_type == "market_crash" and e.source == argentina]
    assert len(crash_events) == 1
