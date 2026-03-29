from aisim.data.loader import load_nations, load_trade, load_alliances, load_profiles
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.components.economy import Economy
from aisim.components.behavior import BehaviorProfile
from aisim.components.relationships import TradeRelationship


def test_load_nations():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    assert reg.id_of("usa") >= 0
    assert reg.id_of("india") >= 0
    econ = ws.get_component(reg.id_of("usa"), Economy)
    assert econ.gdp == 28.78e12


def test_load_trade():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    trade_entities = load_trade("data/world_2026/trade.csv", reg, ws)
    assert len(trade_entities) == 104


def test_load_profiles():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    load_profiles("data/world_2026/profiles.csv", reg, ws)
    bp = ws.get_component(reg.id_of("russia"), BehaviorProfile)
    assert bp.aggression == 0.78


def test_load_alliances():
    reg = EntityRegistry()
    ws = WorldState()
    load_nations("data/world_2026/nations.csv", reg, ws)
    alliance_entities = load_alliances("data/world_2026/alliances.csv", reg, ws)
    assert len(alliance_entities) == 9
