from __future__ import annotations

import tempfile

from aisim.data.loader import (
    load_nations,
    load_trade_edges,
    load_alliance_edges,
    load_profiles,
)
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.behavior import BehaviorProfile


def test_load_nations():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    assert reg.id_of("usa") >= 0
    assert reg.id_of("india") >= 0
    econ = ws.get_component(reg.id_of("usa"), Economy)
    assert econ.gdp > 0


def test_load_trade():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_test_"))
    graph.sync_entities(reg, entity_type="nation")
    edges = load_trade_edges("data/world_2026/trade.csv", reg, graph)
    assert edges >= 400


def test_load_profiles():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    load_profiles("data/world_2026/profiles.csv", reg, ws)
    bp = ws.get_component(reg.id_of("russia"), BehaviorProfile)
    assert bp.aggression > 0


def test_load_alliances():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_test_"))
    graph.sync_entities(reg, entity_type="nation")
    edges = load_alliance_edges("data/world_2026/alliances.csv", reg, graph)
    assert edges >= 50
