from __future__ import annotations

import tempfile

from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.social import Social
from aisim.components.military import Military
from aisim.components.media import Media
from aisim.domains.economics import EconomicsDomain
from aisim.domains.social import SocialDomain
from aisim.domains.military import MilitaryDomain
from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.domains.media import MediaDomain


def test_pandemic_reduces_gdp():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                    trade_balance=0, debt_to_gdp=1.0))
    domain = EconomicsDomain()
    event = SimEvent(time=10.0, priority=1, event_type="pandemic",
                     source=eid, target=None,
                     payload={"gdp_shock": -0.05}, caused_by=[])
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    assert ws.get_component(eid, Economy).gdp < 25e12


def test_financial_crisis_hits_source():
    ws = WorldState()
    eid = ws.create_entity(Economy(gdp=10e12, inflation=0.03, unemployment=0.04,
                                    trade_balance=0, debt_to_gdp=0.5))
    domain = EconomicsDomain()
    event = SimEvent(time=10.0, priority=1, event_type="financial_crisis",
                     source=eid, target=None,
                     payload={"severity": "severe"}, caused_by=[])
    domain.handle_event(event, ws)
    assert ws.get_component(eid, Economy).gdp < 10e12


def test_trade_war_reduces_volume():
    ws = WorldState()
    usa = ws.create_entity(Economy(gdp=25e12, inflation=0.03, unemployment=0.04,
                                    trade_balance=0, debt_to_gdp=1.0))
    china = ws.create_entity(Economy(gdp=18e12, inflation=0.02, unemployment=0.05,
                                      trade_balance=0, debt_to_gdp=0.8))

    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_test_"))
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(china, "china", "nation")
    graph.add_edge("TRADES_WITH", usa, china, {
        "volume": 700e9,
        "tariff_rate": 0.10,
        "dependency_score": 0.3,
        "weight": 0.3 / 3650.0,
        "transfer_fn": "linear_dampened",
        "sectors": "",
        "created_tick": 0.0,
        "updated_tick": 0.0,
    })
    graph.add_edge("TRADES_WITH", china, usa, {
        "volume": 700e9,
        "tariff_rate": 0.10,
        "dependency_score": 0.3,
        "weight": 0.3 / 3650.0,
        "transfer_fn": "linear_dampened",
        "sectors": "",
        "created_tick": 0.0,
        "updated_tick": 0.0,
    })

    domain = EconomicsDomain()
    event = SimEvent(time=10.0, priority=1, event_type="trade_war",
                     source=usa, target=china,
                     payload={"tariff_rate": 0.25}, caused_by=[])
    domain.handle_event(event, ws, graph=graph)

    edges = graph.get_edges_from(usa, "TRADES_WITH")
    trade_edge = next(e for e in edges if e["target_eid"] == china)
    assert trade_edge["volume"] < 700e9


def test_coup_destabilizes():
    ws = WorldState()
    eid = ws.create_entity(
        Social(stability_index=0.6, public_trust=0.5, inequality_gini=0.35, unrest_level=0.2),
    )
    domain = SocialDomain()
    event = SimEvent(time=10.0, priority=1, event_type="coup",
                     source=eid, target=None, payload={}, caused_by=[])
    domain.handle_event(event, ws)
    social = ws.get_component(eid, Social)
    assert social.stability_index < 0.6
    assert social.unrest_level > 0.2


def test_social_media_trend_increases_disinformation():
    ws = WorldState()
    eid = ws.create_entity(
        Media(press_freedom=0.7, disinformation_level=0.2,
              internet_penetration=0.9, state_media_control=0.1),
    )
    domain = MediaDomain()
    event = SimEvent(time=10.0, priority=1, event_type="social_media_trend",
                     source=eid, target=None,
                     payload={"intensity": 0.8}, caused_by=[])
    domain.handle_event(event, ws)
    media = ws.get_component(eid, Media)
    assert media.disinformation_level > 0.2
