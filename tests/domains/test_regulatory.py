from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.regulatory import Regulatory
from aisim.domains.regulatory import RegulatoryDomain


def _make_world():
    ws = WorldState()
    clean = ws.create_entity(
        Regulatory(
            business_freedom=0.82,
            trade_openness=0.72,
            regulatory_quality=0.85,
            corruption_index=0.69,
        )
    )
    corrupt = ws.create_entity(
        Regulatory(
            business_freedom=0.42,
            trade_openness=0.45,
            regulatory_quality=0.30,
            corruption_index=0.15,  # already near crisis threshold
        )
    )
    return ws, clean, corrupt


def test_regulatory_properties():
    d = RegulatoryDomain()
    assert d.name == "regulatory"
    assert d.heartbeat_interval == 30.0
    assert Regulatory in d.owns
    assert "regulation_passed" in d.event_types
    assert "deregulation" in d.event_types
    assert "trade_policy_change" in d.event_types


def test_corruption_dynamics():
    ws, clean, corrupt = _make_world()
    d = RegulatoryDomain()
    graph = _make_graph()

    # High regulatory quality (0.85) counteracts corruption:
    # net = -0.00005 + 0.85 * 0.00003 = -0.00005 + 0.0000255 = -0.0000245 per day
    # Over 30 days the corruption should decrease slightly
    clean_reg = ws.get_component(clean, Regulatory)
    old_ci = clean_reg.corruption_index
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_ci = clean_reg.corruption_index
    # Net rate is negative (worsens slightly) for quality=0.85
    assert new_ci != old_ci

    # Entity with very low regulatory quality worsens faster
    corrupt_reg = ws.get_component(corrupt, Regulatory)
    # corruption_index was 0.15, should change after update
    assert corrupt_reg.corruption_index <= 0.15


def test_regulation_passed_event():
    ws, clean, _ = _make_world()
    d = RegulatoryDomain()

    reg = ws.get_component(clean, Regulatory)
    old_rq = reg.regulatory_quality
    old_bf = reg.business_freedom

    event = SimEvent(
        time=10.0, priority=1, event_type="regulation_passed",
        source=clean, target=None, payload={}, caused_by=[]
    )
    changes = d.handle_event(event, ws)

    assert reg.regulatory_quality > old_rq
    assert reg.business_freedom < old_bf
    assert len(changes) == 2


def test_deregulation_event():
    ws, clean, _ = _make_world()
    d = RegulatoryDomain()

    reg = ws.get_component(clean, Regulatory)
    old_bf = reg.business_freedom
    old_rq = reg.regulatory_quality

    event = SimEvent(
        time=10.0, priority=1, event_type="deregulation",
        source=clean, target=None, payload={}, caused_by=[]
    )
    changes = d.handle_event(event, ws)

    assert reg.business_freedom > old_bf
    assert reg.regulatory_quality < old_rq
    assert len(changes) == 2


def test_trade_openness_convergence():
    ws, clean, _ = _make_world()
    d = RegulatoryDomain()
    graph = _make_graph()

    reg = ws.get_component(clean, Regulatory)
    # trade_openness=0.72 > global mean 0.65, so it should decrease
    old_to = reg.trade_openness
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_to = reg.trade_openness
    assert new_to < old_to


def test_trade_policy_change_event():
    ws, clean, _ = _make_world()
    d = RegulatoryDomain()

    reg = ws.get_component(clean, Regulatory)
    old_to = reg.trade_openness

    event = SimEvent(
        time=5.0, priority=1, event_type="trade_policy_change",
        source=clean, target=None, payload={"amount": 0.10}, caused_by=[]
    )
    changes = d.handle_event(event, ws)

    assert reg.trade_openness > old_to
    assert len(changes) == 1
