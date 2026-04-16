from __future__ import annotations

import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.domains.economics import EconomicsDomain
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.engine.scheduled_dispatcher import ScheduledEventDispatcher


@pytest.fixture
def world_with_one_nation():
    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=1.0e12, inflation=0.02, unemployment=0.04,
                trade_balance=0.0, debt_to_gdp=0.5),
    )
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_test_disp_"))
    graph.add_entity(eid, "usa", "nation")
    return ws, graph, eid


def test_dispatcher_handles_known_event_type(world_with_one_nation):
    ws, graph, eid = world_with_one_nation
    econ_domain = EconomicsDomain()
    disp = ScheduledEventDispatcher([econ_domain])

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    old_gdp = ws.get_component(eid, Economy).gdp
    changes = disp.handle(event, ws, graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    # update_continuous applies baseline growth
    assert new_gdp != old_gdp


def test_dispatcher_ignores_unknown_event_type(world_with_one_nation):
    ws, graph, _ = world_with_one_nation
    disp = ScheduledEventDispatcher([EconomicsDomain()])

    event = SimEvent(
        time=1.0, priority=2, event_type="not_a_scheduled_type",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    changes = disp.handle(event, ws, graph)
    assert changes == []


def test_dispatcher_passes_correct_dt(world_with_one_nation, monkeypatch):
    """Weekly events get dt=7, monthly dt=30, quarterly dt=90."""
    ws, graph, _ = world_with_one_nation
    econ_domain = EconomicsDomain()
    disp = ScheduledEventDispatcher([econ_domain])

    observed_dt = {}
    original = econ_domain.update_continuous

    def spy(world, dt, graph):
        observed_dt["dt"] = dt
        return original(world, dt, graph)

    monkeypatch.setattr(econ_domain, "update_continuous", spy)

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    disp.handle(event, ws, graph)
    assert observed_dt["dt"] == 1.0
