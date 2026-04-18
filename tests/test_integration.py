from aisim.world import World


def test_world_creates_nations():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    assert world.registry.id_of("usa") >= 0
    assert world.registry.id_of("russia") >= 0
    assert world.registry.id_of("china") >= 0
    assert len(world.nation_names) >= 100


def test_world_run_produces_output(capsys):
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.scenario.duration_ticks = 60
    world.run()
    captured = capsys.readouterr()
    assert "EVENT" in captured.out or "gdp" in captured.out.lower() or len(captured.out) > 0


def test_sanction_impacts_trade_balance():
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    russia_id = world.registry.id_of("russia")
    initial_balance = world.state.get_component(russia_id, Economy).trade_balance
    world.scenario.duration_ticks = 60
    world.quiet = True
    world.run()
    final_balance = world.state.get_component(russia_id, Economy).trade_balance
    assert final_balance < initial_balance


def test_world_deterministic():
    from aisim.components.economy import Economy
    w1 = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w1.scenario.duration_ticks = 60
    w1.quiet = True
    w1.run()
    w2 = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w2.scenario.duration_ticks = 60
    w2.quiet = True
    w2.run()
    for name in ["usa", "russia", "china"]:
        e1 = w1.state.get_component(w1.registry.id_of(name), Economy)
        e2 = w2.state.get_component(w2.registry.id_of(name), Economy)
        assert e1.gdp == e2.gdp, f"{name} GDP mismatch"


def test_thirty_nation_baseline():
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/baseline.yaml")
    world.scenario.duration_ticks = 30
    world.quiet = True
    world.run()
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None, f"{name} has no Economy"
        assert econ.gdp > 0, f"{name} has non-positive GDP: {econ.gdp}"


def test_thirty_nation_sanctions():
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.scenario.duration_ticks = 60
    world.quiet = True
    world.run()
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ is not None
        assert econ.gdp > 0, f"{name} has non-positive GDP"


def test_csv_output_produced():
    import tempfile, os
    path = tempfile.mktemp(suffix=".csv")
    try:
        world = World.from_scenario("scenarios/sanctions_cascade.yaml", output_path=path)
        world.scenario.duration_ticks = 30
        world.quiet = True
        world.run()
        world.close()
        assert os.path.exists(path)
        with open(path) as f:
            lines = f.readlines()
            assert len(lines) > 10
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_provenance_recorded():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.scenario.duration_ticks = 60
    world.quiet = True
    world.run()
    recent = world.provenance.query_recent(n=5)
    assert len(recent) > 0


def test_volatility_tracked():
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.scenario.duration_ticks = 60
    world.quiet = True
    world.run()
    top = world.volatility.get_top(n=5)
    assert len(top) > 0
    assert top[0][1] > 0


def test_parquet_output():
    import tempfile, os
    tmpdir = tempfile.mkdtemp()
    world = World.from_scenario("scenarios/sanctions_cascade.yaml", parquet_dir=tmpdir)
    world.scenario.duration_ticks = 30
    world.quiet = True
    world.run()
    world.close()
    parquet_files = [f for f in os.listdir(tmpdir) if f.endswith(".parquet")]
    assert len(parquet_files) >= 1


def test_calibration_short_run():
    from aisim.analysis.calibration import compute_calibration
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    actual = {}
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        actual[name] = {"gdp": econ.gdp}
    world.scenario.duration_ticks = 30
    world.run()
    simulated = {}
    for name in world.nation_names:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        simulated[name] = {"gdp": econ.gdp}
    report = compute_calibration(simulated, actual)
    # After 30 days, USA GDP drift should be modest
    assert report.get_drift("usa", "gdp") < 0.50


def test_military_data_loaded():
    from aisim.components.military import Military
    world = World.from_scenario("scenarios/baseline.yaml")
    usa_id = world.registry.id_of("usa")
    mil = world.state.get_component(usa_id, Military)
    assert mil is not None
    assert mil.strength == 0.95
    assert mil.nuclear_capable is True


def test_demographics_data_loaded():
    from aisim.components.demographics import Demographics
    world = World.from_scenario("scenarios/baseline.yaml")
    india_id = world.registry.id_of("india")
    demo = world.state.get_component(india_id, Demographics)
    assert demo is not None
    assert demo.population > 1_000_000_000
    assert demo.growth_rate > 0


def test_all_domains_loaded():
    """Verify all 11 domains produce data for USA."""
    from aisim.components.energy import Energy
    from aisim.components.climate import Climate
    from aisim.components.social import Social
    from aisim.components.media import Media
    from aisim.components.regulatory import Regulatory
    from aisim.components.finance import Finance
    world = World.from_scenario("scenarios/baseline.yaml")
    usa_id = world.registry.id_of("usa")
    assert world.state.get_component(usa_id, Energy) is not None
    assert world.state.get_component(usa_id, Climate) is not None
    assert world.state.get_component(usa_id, Social) is not None
    assert world.state.get_component(usa_id, Media) is not None
    assert world.state.get_component(usa_id, Regulatory) is not None
    assert world.state.get_component(usa_id, Finance) is not None


def test_eleven_domain_simulation():
    """Full simulation with all 11 domains running."""
    from aisim.components.economy import Economy
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 60
    world.run()
    for name in ["usa", "russia", "china"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ.gdp > 0


def test_history_loaded():
    from aisim.components.history import HistoricalContext
    world = World.from_scenario("scenarios/baseline.yaml")
    india_id = world.registry.id_of("india")
    hist = world.state.get_component(india_id, HistoricalContext)
    assert hist is not None
    assert hist.grievances.get("pakistan", 0) > 0.5
    assert hist.civilizational_bloc == "hindu"


def test_events_persisted_to_kuzu():
    """Running baseline for 30 ticks produces Event nodes in Kuzu."""
    from aisim.world import World
    w = World.from_scenario("scenarios/baseline.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 30
    w.run()

    result = w.graph._conn.execute("MATCH (e:Event) RETURN COUNT(*)")
    n_events = result.get_next()[0]
    # 30 daily + 4 weekly + 1 monthly + etc. Conservative lower bound: 30+
    assert n_events >= 30

    # Verify origin distribution — at least "scheduled" should be present
    result = w.graph._conn.execute(
        "MATCH (e:Event) RETURN e.origin, COUNT(*)"
    )
    origins = {}
    while result.has_next():
        row = result.get_next()
        origins[row[0]] = row[1]
    assert "scheduled" in origins
    w.cleanup()


def test_world_binds_to_branch_dirs_when_branch_manager_given():
    import os
    import tempfile

    from aisim.engine.branch_manager import BranchManager
    from aisim.world import World

    with tempfile.TemporaryDirectory(prefix="aisim_world_br_") as root:
        bm = BranchManager(root_dir=root)
        branch = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/baseline.yaml",
        )

        world = World.from_scenario(
            "scenarios/baseline.yaml",
            branch_manager=bm,
            branch_id=branch.id,
        )
        try:
            assert world._graph_dir == branch.graph_dir
            assert world._checkpoint_dir == branch.checkpoint_dir
        finally:
            world.cleanup()


def test_world_without_branch_manager_still_works():
    """Back-compat: existing callers that don't pass branch_manager keep working."""
    from aisim.world import World

    world = World.from_scenario("scenarios/baseline.yaml")
    try:
        assert world._graph_dir is not None
        assert world._checkpoint_dir is not None
    finally:
        world.cleanup()
