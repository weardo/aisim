from aisim.world import World

_SCENARIO = "scenarios/sanctions_cascade.yaml"


def test_world_creates_two_nations():
    world = World.from_scenario(_SCENARIO)
    assert world.registry.id_of("usa") >= 0
    assert world.registry.id_of("russia") >= 0


def test_world_run_produces_state_changes(capsys):
    world = World.from_scenario(_SCENARIO)
    world.run()
    captured = capsys.readouterr()
    assert "usa" in captured.out.lower() or "russia" in captured.out.lower()


def test_sanction_impacts_trade_balance():
    world = World.from_scenario(_SCENARIO)
    russia_id = world.registry.id_of("russia")
    from aisim.components.economy import Economy
    initial_balance = world.state.get_component(russia_id, Economy).trade_balance
    world.run()
    final_balance = world.state.get_component(russia_id, Economy).trade_balance
    assert final_balance < initial_balance


def test_sanction_affects_gdp_trajectory():
    from aisim.components.economy import Economy
    world_sanctioned = World.from_scenario(_SCENARIO)
    world_sanctioned.run()
    russia_id = world_sanctioned.registry.id_of("russia")
    sanctioned_gdp = world_sanctioned.state.get_component(russia_id, Economy).gdp

    initial_gdp = 1.9e12
    daily_rate = 0.02 / 365.0
    baseline_gdp = initial_gdp * (1 + daily_rate) ** 365
    assert sanctioned_gdp < baseline_gdp


def test_world_deterministic():
    from aisim.components.economy import Economy
    world1 = World.from_scenario(_SCENARIO)
    world1.run()
    world2 = World.from_scenario(_SCENARIO)
    world2.run()

    usa1 = world1.state.get_component(world1.registry.id_of("usa"), Economy)
    usa2 = world2.state.get_component(world2.registry.id_of("usa"), Economy)
    assert usa1.gdp == usa2.gdp

    russia1 = world1.state.get_component(world1.registry.id_of("russia"), Economy)
    russia2 = world2.state.get_component(world2.registry.id_of("russia"), Economy)
    assert russia1.gdp == russia2.gdp


def test_five_nation_scenario():
    world = World.from_scenario(_SCENARIO)
    world.run()
    from aisim.components.economy import Economy
    for name in ["usa", "china", "russia", "eu", "india"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None
        assert econ.gdp > 0


def test_csv_output_produced():
    import tempfile, os
    path = tempfile.mktemp(suffix=".csv")
    try:
        world = World.from_scenario(_SCENARIO, output_path=path)
        world.run()
        assert os.path.exists(path)
        with open(path) as f:
            lines = f.readlines()
            assert len(lines) > 100
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_scenario_deterministic():
    from aisim.components.economy import Economy
    w1 = World.from_scenario(_SCENARIO)
    w1.run()
    w2 = World.from_scenario(_SCENARIO)
    w2.run()
    for name in ["usa", "russia", "china"]:
        e1 = w1.state.get_component(w1.registry.id_of(name), Economy)
        e2 = w2.state.get_component(w2.registry.id_of(name), Economy)
        assert e1.gdp == e2.gdp


def test_provenance_recorded():
    world = World.from_scenario(_SCENARIO)
    world.run()
    recent = world.provenance.query_recent(field="gdp", n=5)
    assert len(recent) > 0


def test_volatility_tracked():
    world = World.from_scenario(_SCENARIO)
    world.run()
    top = world.volatility.get_top(n=5)
    assert len(top) > 0
    # At least one entity should have nonzero volatility
    assert top[0][1] > 0


def test_parquet_output():
    import tempfile, os
    tmpdir = tempfile.mkdtemp()
    world = World.from_scenario(_SCENARIO, parquet_dir=tmpdir)
    world.run()
    world.close()
    parquet_files = [f for f in os.listdir(tmpdir) if f.endswith(".parquet")]
    assert len(parquet_files) >= 1
