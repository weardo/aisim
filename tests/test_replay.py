from aisim.world import World
from aisim.scenario import Scenario


def test_scenario_loads_event_database_field():
    s = Scenario.load("scenarios/replay_2020_2022.yaml")
    assert s.event_database == "data/events"
    assert s.duration_ticks == 1095


def test_replay_scenario_runs():
    world = World.from_scenario("scenarios/replay_2020_2022.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 60  # short run for test speed
    world.run()
    from aisim.components.economy import Economy
    usa_id = world.registry.id_of("usa")
    econ = world.state.get_component(usa_id, Economy)
    assert econ is not None
    assert econ.gdp > 0


def test_replay_loads_events_from_database():
    world = World.from_scenario("scenarios/replay_2020_2022.yaml")
    world.quiet = True
    # Events should be scheduled from the event database
    # The clock should have events beyond the scenario's own events list
    assert world.stream.peek() < float("inf")  # events are scheduled


def test_run_to_works():
    world = World.from_scenario("scenarios/replay_2020_2022.yaml")
    world.quiet = True
    from aisim.components.economy import Economy

    # Run to day 30
    world.run_to(30.0)
    usa_id = world.registry.id_of("usa")
    gdp_at_30 = world.state.get_component(usa_id, Economy).gdp

    # Run to day 60
    world.run_to(60.0)
    gdp_at_60 = world.state.get_component(usa_id, Economy).gdp

    # GDP should have changed between day 30 and 60
    assert gdp_at_60 != gdp_at_30


def test_run_to_is_incremental():
    """run_to(30) then run_to(60) should produce same result as run_to(60) alone."""
    from aisim.components.economy import Economy

    # Run in two steps
    w1 = World.from_scenario("scenarios/replay_2020_2022.yaml")
    w1.quiet = True
    w1.run_to(30.0)
    w1.run_to(60.0)
    gdp1 = w1.state.get_component(w1.registry.id_of("usa"), Economy).gdp

    # Run in one step
    w2 = World.from_scenario("scenarios/replay_2020_2022.yaml")
    w2.quiet = True
    w2.run_to(60.0)
    gdp2 = w2.state.get_component(w2.registry.id_of("usa"), Economy).gdp

    assert gdp1 == gdp2


def test_cleanup_does_not_crash():
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 10
    world.run()
    world.cleanup()  # should not raise
