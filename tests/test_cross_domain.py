import tempfile

from aisim.engine.ecs import WorldState
from aisim.engine.graph_store import GraphStore
from aisim.components.economy import Economy
from aisim.components.military import Military
from aisim.components.social import Social
from aisim.components.technology import Technology
from aisim.components.finance import Finance
from aisim.components.climate import Climate
from aisim.components.regulatory import Regulatory
from aisim.components.demographics import Demographics
from aisim.components.energy import Energy
from aisim.components.behavior import BehaviorProfile
from aisim.components.media import Media
from aisim.domains.economics import EconomicsDomain


def _make_graph() -> GraphStore:
    return GraphStore(tempfile.mkdtemp(prefix="aisim_test_graph_"))


def _make_full_entity(ws, **overrides):
    """Create an entity with all components for cross-domain testing."""
    defaults = dict(
        gdp=10e12, inflation=0.03, unemployment=0.05, trade_balance=0, debt_to_gdp=0.5,
        strength=0.5, readiness=0.7, spending_gdp_ratio=0.02, active_conflicts=0, nuclear_capable=False,
        stability_index=0.7, public_trust=0.5, inequality_gini=0.35, unrest_level=0.1,
        innovation_index=0.5, rd_spending_gdp=0.02, digital_infrastructure=0.7, tech_workforce_ratio=0.08,
        interest_rate=0.03, exchange_rate_index=1.0, stock_market_index=1.0, foreign_reserves=100e9,
        disaster_risk=0.2, co2_emissions=1e9, temperature_anomaly=1.2, green_policy_score=0.4,
        business_freedom=0.7, trade_openness=0.6, regulatory_quality=0.7, corruption_index=0.6,
        population=100e6, growth_rate=0.01, median_age=35.0, urbanization=0.7,
        oil_production=100000, oil_reserves=1e9, renewable_share=0.2, energy_independence=0.5, energy_price_index=1.0,
        press_freedom=0.6, disinformation_level=0.2, internet_penetration=0.7, state_media_control=0.3,
        aggression=0.5, risk_tolerance=0.5, cooperation_bias=0.5, economic_priority=0.5,
    )
    defaults.update(overrides)
    d = defaults
    return ws.create_entity(
        Economy(gdp=d["gdp"], inflation=d["inflation"], unemployment=d["unemployment"],
                trade_balance=d["trade_balance"], debt_to_gdp=d["debt_to_gdp"]),
        Military(strength=d["strength"], readiness=d["readiness"],
                 spending_gdp_ratio=d["spending_gdp_ratio"],
                 active_conflicts=d["active_conflicts"], nuclear_capable=d["nuclear_capable"]),
        Social(stability_index=d["stability_index"], public_trust=d["public_trust"],
               inequality_gini=d["inequality_gini"], unrest_level=d["unrest_level"]),
        Technology(innovation_index=d["innovation_index"], rd_spending_gdp=d["rd_spending_gdp"],
                   digital_infrastructure=d["digital_infrastructure"],
                   tech_workforce_ratio=d["tech_workforce_ratio"]),
        Finance(interest_rate=d["interest_rate"], exchange_rate_index=d["exchange_rate_index"],
                stock_market_index=d["stock_market_index"], foreign_reserves=d["foreign_reserves"]),
        Climate(co2_emissions=d["co2_emissions"], temperature_anomaly=d["temperature_anomaly"],
                disaster_risk=d["disaster_risk"], green_policy_score=d["green_policy_score"]),
        Regulatory(business_freedom=d["business_freedom"], trade_openness=d["trade_openness"],
                   regulatory_quality=d["regulatory_quality"], corruption_index=d["corruption_index"]),
        Demographics(population=d["population"], growth_rate=d["growth_rate"],
                     median_age=d["median_age"], urbanization=d["urbanization"]),
        Energy(oil_production=d["oil_production"], oil_reserves=d["oil_reserves"],
               renewable_share=d["renewable_share"], energy_independence=d["energy_independence"],
               energy_price_index=d["energy_price_index"]),
        Media(press_freedom=d["press_freedom"], disinformation_level=d["disinformation_level"],
              internet_penetration=d["internet_penetration"], state_media_control=d["state_media_control"]),
        BehaviorProfile(aggression=d["aggression"], risk_tolerance=d["risk_tolerance"],
                        cooperation_bias=d["cooperation_bias"], economic_priority=d["economic_priority"]),
    )


def test_military_spending_drags_gdp():
    ws = WorldState()
    # Neutralize boosting factors; only military spending is extreme
    eid = _make_full_entity(ws,
        spending_gdp_ratio=0.08,  # 8% = way above 2%
        innovation_index=0.0, rd_spending_gdp=0.0, digital_infrastructure=0.0,
        business_freedom=0.0, growth_rate=0.0, median_age=35.0,
    )
    domain = EconomicsDomain()
    graph = _make_graph()
    old_gdp = ws.get_component(eid, Economy).gdp
    domain.update_continuous(ws, dt=30.0, graph=graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    # High military spending should drag GDP below baseline growth
    baseline_growth = old_gdp * (0.02 / 365.0) * 30.0
    actual_growth = new_gdp - old_gdp
    assert actual_growth < baseline_growth


def test_war_drags_gdp():
    ws = WorldState()
    eid = _make_full_entity(ws, active_conflicts=2)
    domain = EconomicsDomain()
    graph = _make_graph()
    old_gdp = ws.get_component(eid, Economy).gdp
    domain.update_continuous(ws, dt=30.0, graph=graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    baseline_growth = old_gdp * (0.02 / 365.0) * 30.0
    actual_growth = new_gdp - old_gdp
    assert actual_growth < baseline_growth


def test_innovation_boosts_gdp():
    ws = WorldState()
    low_tech = _make_full_entity(ws, innovation_index=0.1, rd_spending_gdp=0.001)
    high_tech = _make_full_entity(ws, innovation_index=0.9, rd_spending_gdp=0.04)
    domain = EconomicsDomain()
    graph = _make_graph()
    old_low = ws.get_component(low_tech, Economy).gdp
    old_high = ws.get_component(high_tech, Economy).gdp
    domain.update_continuous(ws, dt=30.0, graph=graph)
    growth_low = ws.get_component(low_tech, Economy).gdp - old_low
    growth_high = ws.get_component(high_tech, Economy).gdp - old_high
    assert growth_high > growth_low


def test_unrest_drags_gdp():
    ws = WorldState()
    eid = _make_full_entity(ws, unrest_level=0.8, stability_index=0.2)
    domain = EconomicsDomain()
    graph = _make_graph()
    old_gdp = ws.get_component(eid, Economy).gdp
    domain.update_continuous(ws, dt=30.0, graph=graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    baseline_growth = old_gdp * (0.02 / 365.0) * 30.0
    actual_growth = new_gdp - old_gdp
    assert actual_growth < baseline_growth


def test_high_rates_drag_gdp():
    ws = WorldState()
    # Neutralize boosting factors; only high interest rate is extreme
    eid = _make_full_entity(ws,
        interest_rate=0.15, inflation=0.03,  # 12% real rate
        innovation_index=0.0, rd_spending_gdp=0.0, digital_infrastructure=0.0,
        business_freedom=0.0, growth_rate=0.0, median_age=35.0,
    )
    domain = EconomicsDomain()
    graph = _make_graph()
    old_gdp = ws.get_component(eid, Economy).gdp
    domain.update_continuous(ws, dt=30.0, graph=graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    baseline_growth = old_gdp * (0.02 / 365.0) * 30.0
    actual_growth = new_gdp - old_gdp
    assert actual_growth < baseline_growth


def test_custom_coefficients_change_gdp():
    """Different coefficients should produce different GDP."""
    from aisim.calibration.coefficients import Coefficients

    ws1 = WorldState()
    eid1 = _make_full_entity(ws1, spending_gdp_ratio=0.06, active_conflicts=0)
    domain1 = EconomicsDomain()
    graph1 = _make_graph()
    old_gdp1 = ws1.get_component(eid1, Economy).gdp
    domain1.update_continuous(ws1, dt=30.0, graph=graph1)
    growth1 = ws1.get_component(eid1, Economy).gdp - old_gdp1

    ws2 = WorldState()
    ws2.coefficients = Coefficients(military_gdp_drag=0.01)
    eid2 = _make_full_entity(ws2, spending_gdp_ratio=0.06, active_conflicts=0)
    domain2 = EconomicsDomain()
    graph2 = _make_graph()
    old_gdp2 = ws2.get_component(eid2, Economy).gdp
    domain2.update_continuous(ws2, dt=30.0, graph=graph2)
    growth2 = ws2.get_component(eid2, Economy).gdp - old_gdp2

    assert growth2 < growth1


def test_taylor_smoothing_coefficient():
    from aisim.calibration.coefficients import Coefficients
    from aisim.domains.finance import FinanceDomain

    ws = WorldState()
    ws.coefficients = Coefficients(taylor_smoothing=0.50)
    eid = _make_full_entity(ws, interest_rate=0.01, inflation=0.10)
    domain = FinanceDomain()
    graph = _make_graph()
    domain.update_continuous(ws, dt=7.0, graph=graph)
    fast_rate = ws.get_component(eid, Finance).interest_rate

    ws2 = WorldState()
    ws2.coefficients = Coefficients(taylor_smoothing=0.99)
    eid2 = _make_full_entity(ws2, interest_rate=0.01, inflation=0.10)
    domain2 = FinanceDomain()
    domain2.update_continuous(ws2, dt=7.0, graph=graph)
    slow_rate = ws2.get_component(eid2, Finance).interest_rate

    assert fast_rate > slow_rate


def test_scale_guard_prevents_runaway():
    """Even with extreme inputs, GDP doesn't change more than 1% per day."""
    ws = WorldState()
    eid = _make_full_entity(ws,
        spending_gdp_ratio=0.5, active_conflicts=10, unrest_level=1.0,
        stability_index=0.0, interest_rate=0.5, inflation=0.01,
        disaster_risk=1.0, corruption_index=0.0,
    )
    domain = EconomicsDomain()
    graph = _make_graph()
    old_gdp = ws.get_component(eid, Economy).gdp
    domain.update_continuous(ws, dt=1.0, graph=graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    daily_change = abs(new_gdp - old_gdp) / old_gdp
    assert daily_change <= 0.011  # max 1% + small baseline growth
