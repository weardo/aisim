def test_corporations_loaded():
    from aisim.world import World
    from aisim.components.corporation import Corporation
    world = World.from_scenario("scenarios/baseline.yaml")
    apple_id = world.registry.id_of("apple")
    corp = world.state.get_component(apple_id, Corporation)
    assert corp is not None
    assert corp.headquarters == "usa"
    assert corp.revenue > 0
