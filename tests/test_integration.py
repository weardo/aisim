from aisim.world import World


def test_world_creates_two_nations():
    world = World()
    assert world.registry.id_of("usa") >= 0
    assert world.registry.id_of("russia") >= 0


def test_world_run_produces_state_changes(capsys):
    world = World()
    world.run(ticks=60)
    captured = capsys.readouterr()
    assert "usa" in captured.out.lower() or "russia" in captured.out.lower()


def test_sanction_impacts_trade_balance():
    world = World()
    russia_id = world.registry.id_of("russia")
    from aisim.components.economy import Economy
    initial_balance = world.state.get_component(russia_id, Economy).trade_balance
    world.run(ticks=60)
    final_balance = world.state.get_component(russia_id, Economy).trade_balance
    assert final_balance < initial_balance


def test_sanction_affects_gdp_trajectory():
    from aisim.components.economy import Economy
    world_sanctioned = World()
    world_sanctioned.run(ticks=60)
    russia_id = world_sanctioned.registry.id_of("russia")
    sanctioned_gdp = world_sanctioned.state.get_component(russia_id, Economy).gdp

    initial_gdp = 1.9e12
    daily_rate = 0.02 / 365.0
    baseline_gdp = initial_gdp * (1 + daily_rate) ** 60
    assert sanctioned_gdp < baseline_gdp


def test_world_deterministic():
    from aisim.components.economy import Economy
    world1 = World()
    world1.run(ticks=60)
    world2 = World()
    world2.run(ticks=60)

    usa1 = world1.state.get_component(world1.registry.id_of("usa"), Economy)
    usa2 = world2.state.get_component(world2.registry.id_of("usa"), Economy)
    assert usa1.gdp == usa2.gdp

    russia1 = world1.state.get_component(world1.registry.id_of("russia"), Economy)
    russia2 = world2.state.get_component(world2.registry.id_of("russia"), Economy)
    assert russia1.gdp == russia2.gdp
