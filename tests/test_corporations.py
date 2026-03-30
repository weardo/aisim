def test_shadow_entities_loaded():
    from aisim.world import World
    from aisim.components.corporation import Corporation
    world = World.from_scenario("scenarios/baseline.yaml")
    sinaloa_id = world.registry.id_of("sinaloa_cartel")
    corp = world.state.get_component(sinaloa_id, Corporation)
    assert corp is not None
    assert corp.corp_type == "criminal"
    assert corp.headquarters == "mexico"


def test_corporations_loaded():
    from aisim.world import World
    from aisim.components.corporation import Corporation
    world = World.from_scenario("scenarios/baseline.yaml")
    apple_id = world.registry.id_of("apple")
    corp = world.state.get_component(apple_id, Corporation)
    assert corp is not None
    assert corp.headquarters == "usa"
    assert corp.revenue > 0


def test_corporate_domain_runs():
    from aisim.world import World
    world = World.from_scenario("scenarios/baseline.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 30
    world.run()
    # Just verify it doesn't crash with corporate domain active
    from aisim.components.corporation import Corporation
    apple_id = world.registry.id_of("apple")
    corp = world.state.get_component(apple_id, Corporation)
    assert corp is not None
