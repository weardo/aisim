from __future__ import annotations

import tempfile

from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.domains.economics import EconomicsDomain


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))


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
    return ws, usa, russia


def test_economics_domain_properties():
    domain = EconomicsDomain()
    assert domain.name == "economics"
    assert domain.heartbeat_interval == 1.0
    assert Economy in domain.owns
    assert "sanction_imposed" in domain.event_types


def test_handle_sanction_reduces_trade_volume():
    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    graph = _make_graph()
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    props = {
        "volume": 30e9,
        "tariff_rate": 0.05,
        "dependency_score": 0.3,
        "weight": 0.0001,
        "transfer_fn": "linear_dampened",
        "sectors": "",
        "created_tick": 0.0,
        "updated_tick": 0.0,
    }
    graph.add_edge("TRADES_WITH", usa, russia, props)
    graph.add_edge("TRADES_WITH", russia, usa, props)

    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy", "sectors": ["energy", "finance"]},
        caused_by=[],
    )
    changes = domain.handle_event(event, ws, graph=graph)
    assert len(changes) > 0

    edges = graph.get_edges_from(usa, "TRADES_WITH")
    edge = next(e for e in edges if e["target_eid"] == russia)
    assert edge["volume"] < 30e9  # heavy = 80% reduction


def test_sanction_also_reduces_trade_balance():
    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    graph = _make_graph()
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    props = {
        "volume": 30e9,
        "tariff_rate": 0.05,
        "dependency_score": 0.3,
        "weight": 0.0001,
        "transfer_fn": "linear_dampened",
        "sectors": "",
        "created_tick": 0.0,
        "updated_tick": 0.0,
    }
    graph.add_edge("TRADES_WITH", usa, russia, props)
    graph.add_edge("TRADES_WITH", russia, usa, props)

    initial_balance = ws.get_component(russia, Economy).trade_balance
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia,
        payload={"severity": "heavy"}, caused_by=[],
    )
    domain.handle_event(event, ws, graph=graph)
    final_balance = ws.get_component(russia, Economy).trade_balance
    assert final_balance < initial_balance


def test_update_continuous_changes_gdp():
    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    graph = _make_graph()
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(russia, "russia", "nation")
    props = {
        "volume": 30e9,
        "tariff_rate": 0.05,
        "dependency_score": 0.3,
        "weight": 0.01,
        "transfer_fn": "proportional",
        "sectors": "",
        "created_tick": 0.0,
        "updated_tick": 0.0,
    }
    graph.add_edge("TRADES_WITH", russia, usa, props)

    initial_gdp = ws.get_component(usa, Economy).gdp
    domain.update_continuous(ws, dt=1.0, graph=graph)
    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != initial_gdp


def test_check_thresholds_no_crisis():
    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    events = domain.check_thresholds(ws)
    assert events == []


def test_economics_compute_cascade_effect_trades_with_depth_1():
    """A 1-hop TRADES_WITH path returns an Economy.gdp AttributeEffect."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario",
    )
    effects = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3, "volume": 30e9})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    # At least one Economy.gdp effect; sign is negative (sanction dampens partner)
    gdp_effects = [e for e in effects
                   if e.component == "Economy" and e.field == "gdp"]
    assert len(gdp_effects) >= 1
    assert gdp_effects[0].delta < 0
    assert gdp_effects[0].horizon in {"immediate", "medium", "long"}


def test_economics_compute_cascade_effect_depth_2_attenuates():
    """A 2-hop path produces a smaller effect than a 1-hop."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, usa, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario",
    )
    shallow = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    deep = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("TRADES_WITH", {"weight": 0.3}),
              ("TRADES_WITH", {"weight": 0.3})],
        attenuation=0.09,  # 0.3 * 0.3
        event=event,
        world=ws,
    )
    shallow_gdp = abs(next(e for e in shallow
                           if e.component == "Economy" and e.field == "gdp").delta)
    deep_gdp = abs(next(e for e in deep
                        if e.component == "Economy" and e.field == "gdp").delta)
    assert deep_gdp < shallow_gdp


def test_economics_compute_cascade_effect_non_trades_path_is_noop():
    """A path without TRADES_WITH returns no economics effects."""
    from aisim.domains.economics import EconomicsDomain
    from aisim.engine.event_bus import SimEvent

    ws, _, russia = _make_world_with_two_nations()
    domain = EconomicsDomain()
    event = SimEvent(
        time=30.0, priority=1, event_type="alliance_formed",
        source=0, target=None, payload={}, caused_by=[], origin="scenario",
    )
    effects = domain.compute_cascade_effect(
        entity_eid=russia,
        path=[("CULTURAL_TIES", {"weight": 0.3})],
        attenuation=0.3,
        event=event,
        world=ws,
    )
    assert effects == []
