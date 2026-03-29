from __future__ import annotations

from aisim.world import World


def test_cascades_dont_crash():
    """Full simulation with all cascades active should complete without error."""
    world = World.from_scenario("scenarios/sanctions_cascade.yaml")
    world.quiet = True
    world.scenario.duration_ticks = 365
    world.run()
    # All nations should still have positive GDP
    from aisim.components.economy import Economy
    for name in ["usa", "russia", "china"]:
        eid = world.registry.id_of(name)
        econ = world.state.get_component(eid, Economy)
        assert econ.gdp > 0, f"{name} GDP collapsed"


def test_protest_fires_from_high_unrest():
    """Set high unrest, run briefly, verify protest event logic fires."""
    from aisim.engine.ecs import WorldState
    from aisim.components.social import Social
    from aisim.domains.social import SocialDomain

    ws = WorldState()
    eid = ws.create_entity(Social(
        stability_index=0.3, public_trust=0.2,
        inequality_gini=0.5, unrest_level=0.8,
    ))
    domain = SocialDomain()
    events = domain.check_thresholds(ws, current_time=1.0)
    protest_events = [e for e in events if e.event_type == "protest"]
    assert len(protest_events) > 0


def test_economic_crisis_cascades_to_social():
    """Economic crisis should increase unrest."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.economy import Economy
    from aisim.components.social import Social
    from aisim.domains.social import SocialDomain

    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=1e12, inflation=0.1, unemployment=0.3,
                trade_balance=0, debt_to_gdp=0.5),
        Social(stability_index=0.5, public_trust=0.5,
               inequality_gini=0.4, unrest_level=0.2),
    )
    domain = SocialDomain()
    event = SimEvent(
        time=10.0, priority=1, event_type="economic_crisis",
        source=eid, target=None, payload={}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    social = ws.get_component(eid, Social)
    assert social.unrest_level > 0.2  # increased
    assert social.public_trust < 0.5  # decreased


def test_economic_crisis_cascades_to_finance():
    """Economic crisis should crash stock market by 15%."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.finance import Finance
    from aisim.domains.finance import FinanceDomain

    ws = WorldState()
    eid = ws.create_entity(Finance(
        interest_rate=0.05, exchange_rate_index=1.0,
        stock_market_index=1.0, foreign_reserves=1e11,
    ))
    domain = FinanceDomain()
    event = SimEvent(
        time=5.0, priority=1, event_type="economic_crisis",
        source=eid, target=None, payload={}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    fin = ws.get_component(eid, Finance)
    assert abs(fin.stock_market_index - 0.85) < 1e-9  # 15% crash


def test_currency_crisis_cascades_to_economics():
    """Currency crisis should drive inflation up by 0.05."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.economy import Economy
    from aisim.domains.economics import EconomicsDomain

    ws = WorldState()
    eid = ws.create_entity(Economy(
        gdp=1e12, inflation=0.05, unemployment=0.1,
        trade_balance=-1e9, debt_to_gdp=0.4,
    ))
    domain = EconomicsDomain()
    event = SimEvent(
        time=5.0, priority=1, event_type="currency_crisis",
        source=eid, target=None, payload={}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    econ = ws.get_component(eid, Economy)
    assert abs(econ.inflation - 0.10) < 1e-9


def test_social_crisis_triggers_crackdown_for_aggressive_nation():
    """Authoritarian (high aggression) nation facing social_crisis emits crackdown."""
    from aisim.engine.ecs import WorldState
    from aisim.components.social import Social
    from aisim.components.behavior import BehaviorProfile
    from aisim.domains.social import SocialDomain

    ws = WorldState()
    eid = ws.create_entity(
        Social(stability_index=0.1, public_trust=0.3,
               inequality_gini=0.4, unrest_level=0.5),
        BehaviorProfile(aggression=0.8, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.5),
    )
    domain = SocialDomain()
    events = domain.check_thresholds(ws, current_time=1.0)
    crackdown_events = [e for e in events if e.event_type == "crackdown"]
    assert len(crackdown_events) > 0


def test_protest_cascades_to_media():
    """Protest event should increase disinformation level."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.media import Media
    from aisim.domains.media import MediaDomain

    ws = WorldState()
    eid = ws.create_entity(Media(
        press_freedom=0.5, state_media_control=0.3,
        disinformation_level=0.2, internet_penetration=0.6,
    ))
    domain = MediaDomain()
    event = SimEvent(
        time=5.0, priority=1, event_type="protest",
        source=eid, target=None, payload={}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    media = ws.get_component(eid, Media)
    assert media.disinformation_level > 0.2


def test_military_crisis_reduces_aggression():
    """Military crisis should reduce aggression via geopolitics."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.behavior import BehaviorProfile
    from aisim.domains.geopolitics import GeopoliticsDomain

    ws = WorldState()
    eid = ws.create_entity(
        BehaviorProfile(aggression=0.7, risk_tolerance=0.5,
                        cooperation_bias=0.3, economic_priority=0.5),
    )
    domain = GeopoliticsDomain()
    event = SimEvent(
        time=5.0, priority=1, event_type="military_crisis",
        source=eid, target=None, payload={}, caused_by=[],
    )
    changes = domain.handle_event(event, ws)
    assert len(changes) > 0
    profile = ws.get_component(eid, BehaviorProfile)
    assert profile.aggression < 0.7


def test_natural_disaster_hits_economics_and_demographics():
    """Natural disaster should reduce GDP and population."""
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent
    from aisim.components.economy import Economy
    from aisim.components.demographics import Demographics
    from aisim.domains.economics import EconomicsDomain
    from aisim.domains.demographics import DemographicsDomain

    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=1e12, inflation=0.03, unemployment=0.05,
                trade_balance=1e9, debt_to_gdp=0.4),
        Demographics(population=1e8, growth_rate=0.01, urbanization=0.7, median_age=35),
    )
    econ_domain = EconomicsDomain()
    demo_domain = DemographicsDomain()
    event = SimEvent(
        time=5.0, priority=1, event_type="natural_disaster",
        source=eid, target=eid, payload={}, caused_by=[],
    )
    econ_changes = econ_domain.handle_event(event, ws)
    demo_changes = demo_domain.handle_event(event, ws)
    assert len(econ_changes) > 0
    assert len(demo_changes) > 0
    econ = ws.get_component(eid, Economy)
    demo = ws.get_component(eid, Demographics)
    assert econ.gdp < 1e12
    assert demo.population < 1e8


def test_cooldown_prevents_repeated_events():
    """Same event type should not fire again within cooldown window."""
    from aisim.engine.ecs import WorldState
    from aisim.components.social import Social
    from aisim.domains.social import SocialDomain

    ws = WorldState()
    eid = ws.create_entity(Social(
        stability_index=0.3, public_trust=0.2,
        inequality_gini=0.5, unrest_level=0.8,
    ))
    domain = SocialDomain()
    # First fire at t=1
    events1 = domain.check_thresholds(ws, current_time=1.0)
    protest1 = [e for e in events1 if e.event_type == "protest"]
    assert len(protest1) == 1

    # Second check 3 days later (within 7-day cooldown for protest)
    events2 = domain.check_thresholds(ws, current_time=4.0)
    protest2 = [e for e in events2 if e.event_type == "protest"]
    assert len(protest2) == 0  # blocked by cooldown

    # Third check 8 days after first (after cooldown expires)
    events3 = domain.check_thresholds(ws, current_time=9.0)
    protest3 = [e for e in events3 if e.event_type == "protest"]
    assert len(protest3) == 1  # fires again
