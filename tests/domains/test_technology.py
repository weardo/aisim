from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
import tempfile
from aisim.engine.graph_store import GraphStore


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))
from aisim.components.economy import Economy
from aisim.components.technology import Technology
from aisim.domains.technology import TechnologyDomain


def _make_world():
    ws = WorldState()
    usa = ws.create_entity(
        Economy(gdp=28.78e12, inflation=0.029, unemployment=0.039,
                trade_balance=-1.07e12, debt_to_gdp=1.22),
        Technology(innovation_index=0.90, rd_spending_gdp=0.035,
                   digital_infrastructure=0.92, tech_workforce_ratio=0.12),
    )
    nigeria = ws.create_entity(
        Economy(gdp=391e9, inflation=0.282, unemployment=0.053,
                trade_balance=-5e9, debt_to_gdp=0.38),
        Technology(innovation_index=0.20, rd_spending_gdp=0.001,
                   digital_infrastructure=0.35, tech_workforce_ratio=0.02),
    )
    return ws, usa, nigeria


def test_technology_properties():
    d = TechnologyDomain()
    assert d.name == "technology"
    assert d.heartbeat_interval == 30.0
    assert Technology in d.owns


def test_innovation_grows_with_rd():
    ws, usa, _ = _make_world()
    d = TechnologyDomain()
    graph = _make_graph()
    old_index = ws.get_component(usa, Technology).innovation_index
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_index = ws.get_component(usa, Technology).innovation_index
    assert new_index > old_index


def test_digital_infra_improves_for_developing():
    ws, _, nigeria = _make_world()
    d = TechnologyDomain()
    graph = _make_graph()
    old_infra = ws.get_component(nigeria, Technology).digital_infrastructure
    d.update_continuous(ws, dt=30.0, graph=graph)
    new_infra = ws.get_component(nigeria, Technology).digital_infrastructure
    assert new_infra > old_infra


def test_tech_breakthrough():
    ws, usa, _ = _make_world()
    d = TechnologyDomain()
    old = ws.get_component(usa, Technology).innovation_index
    event = SimEvent(time=10.0, priority=1, event_type="tech_breakthrough",
                     source=usa, target=None, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert ws.get_component(usa, Technology).innovation_index > old


def test_tech_sanctions_reduce_infra():
    ws, usa, nigeria = _make_world()
    d = TechnologyDomain()
    old_infra = ws.get_component(nigeria, Technology).digital_infrastructure
    event = SimEvent(time=10.0, priority=1, event_type="tech_sanctions",
                     source=usa, target=nigeria, payload={}, caused_by=[])
    d.handle_event(event, ws)
    assert ws.get_component(nigeria, Technology).digital_infrastructure < old_infra


def test_sanctions_reduce_innovation_growth():
    ws, usa, nigeria = _make_world()
    # Sanction nigeria by adding a SANCTIONS edge in the graph
    graph = _make_graph()
    graph.add_entity(usa, "usa", "nation")
    graph.add_entity(nigeria, "nigeria", "nation")
    graph.add_edge("SANCTIONS", usa, nigeria, {
        "severity": "moderate", "target_sectors": "technology",
        "weight": 0.5, "created_tick": 0.0, "updated_tick": 0.0,
    })

    d_sanctioned = TechnologyDomain()
    old_index = ws.get_component(nigeria, Technology).innovation_index
    d_sanctioned.update_continuous(ws, dt=30.0, graph=graph)
    sanctioned_growth = ws.get_component(nigeria, Technology).innovation_index - old_index

    # Without sanctions — fresh world, fresh graph without the SANCTIONS edge
    ws2, usa2, nigeria2 = _make_world()
    graph2 = _make_graph()
    graph2.add_entity(usa2, "usa", "nation")
    graph2.add_entity(nigeria2, "nigeria", "nation")
    d_normal = TechnologyDomain()
    old_index2 = ws2.get_component(nigeria2, Technology).innovation_index
    d_normal.update_continuous(ws2, dt=30.0, graph=graph2)
    normal_growth = ws2.get_component(nigeria2, Technology).innovation_index - old_index2

    assert sanctioned_growth < normal_growth


def test_technology_data_loaded():
    from aisim.world import World
    world = World.from_scenario("scenarios/baseline.yaml")
    south_korea_id = world.registry.id_of("south_korea")
    tech = world.state.get_component(south_korea_id, Technology)
    assert tech is not None
    assert tech.innovation_index > 0
