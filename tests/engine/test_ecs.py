from aisim.components.economy import Economy, ECONOMY_BOUNDS
from aisim.components.relationships import TradeRelationship


def test_economy_creation():
    e = Economy(
        gdp=25e12,
        inflation=0.03,
        unemployment=0.04,
        trade_balance=-500e9,
        debt_to_gdp=1.2,
    )
    assert e.gdp == 25e12
    assert e.inflation == 0.03


def test_economy_bounds_defined():
    assert "gdp" in ECONOMY_BOUNDS
    assert ECONOMY_BOUNDS["gdp"] == (0, 200e12)
    assert ECONOMY_BOUNDS["inflation"] == (-0.5, 10.0)
    assert ECONOMY_BOUNDS["unemployment"] == (0.0, 1.0)


def test_trade_relationship_creation():
    tr = TradeRelationship(
        parties=[0, 1],
        volume=700e9,
        tariff_rate=0.15,
        dependency_score=0.3,
    )
    assert tr.volume == 700e9
    assert tr.parties == [0, 1]


from aisim.engine.ecs import EntityRegistry


def test_registry_register_and_lookup():
    reg = EntityRegistry()
    usa_id = reg.register("usa")
    russia_id = reg.register("russia")
    assert usa_id != russia_id
    assert reg.id_of("usa") == usa_id
    assert reg.name_of(usa_id) == "usa"


def test_registry_duplicate_name_raises():
    reg = EntityRegistry()
    reg.register("usa")
    try:
        reg.register("usa")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass


def test_registry_unknown_name_raises():
    reg = EntityRegistry()
    try:
        reg.id_of("nonexistent")
        assert False, "Should have raised KeyError"
    except KeyError:
        pass


def test_registry_unknown_id_raises():
    reg = EntityRegistry()
    try:
        reg.name_of(999)
        assert False, "Should have raised KeyError"
    except KeyError:
        pass
