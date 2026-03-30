"""Populate the rules database from current Python domain code.

All rules are inserted with enabled=FALSE. Migration enables them
one domain at a time after verifying output parity.
"""

import duckdb
import os
import sys

# Add project to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aisim.calibration.coefficients import Coefficients
from aisim.calibration.optimizer import SEARCH_BOUNDS


def populate(db_path: str) -> None:
    con = duckdb.connect(db_path)

    # 1. Coefficients (22 from Coefficients dataclass)
    defaults = Coefficients()
    for name in defaults.field_names():
        value = getattr(defaults, name)
        bounds = SEARCH_BOUNDS.get(name, (value * 0.5, value * 2.0))
        con.execute("""
            INSERT INTO coefficients (name, value, default_value, lower_bound, upper_bound, description)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (name) DO UPDATE SET value = excluded.value
        """, [name, value, value, bounds[0], bounds[1], f"From Coefficients dataclass"])

    # 2. Continuous rules
    # Start with the 13 economics cross-domain effects
    rules = [
        # Economics cross-domain (from economics.py update_continuous)
        (1, "military_spending_drags_gdp", "cross_domain", "Military", "spending_gdp_ratio", None, None,
         "Economy", "gdp", "linear_drag", 0.02, ">", "military_gdp_drag", 0, 365, None, None, None,
         "same_entity", 10, False, "Dunne-Tian: excess military spending reduces GDP"),

        (2, "war_drags_gdp", "cross_domain", "Military", "active_conflicts", None, None,
         "Economy", "gdp", "linear_drag", 0, ">", "war_gdp_drag", 0, 365, None, None, None,
         "same_entity", 11, False, "RAND: active conflicts reduce GDP"),

        (3, "energy_drives_inflation", "cross_domain", "Energy", "energy_price_index", None, None,
         "Economy", "inflation", "linear_pressure", 1.0, ">", "energy_inflation_pass", 0, 365, None, None, None,
         "same_entity", 12, False, "IMF: energy price pass-through to inflation"),

        (4, "unrest_drags_gdp", "cross_domain", "Social", "unrest_level", None, None,
         "Economy", "gdp", "linear_drag", 0, ">", "unrest_gdp_drag", 0, 365, None, None, None,
         "same_entity", 13, False, "Alesina-Perotti: social unrest reduces GDP"),

        (5, "instability_drags_gdp", "cross_domain", "Social", "stability_index", None, None,
         "Economy", "gdp", "linear_drag", 0, "<", "instability_gdp_drag", 0.5, 365, None, None, None,
         "same_entity", 14, False, "Barro: low stability reduces GDP when < 0.5"),

        (6, "tech_boosts_gdp", "cross_domain", "Technology", "innovation_index", "rd_spending_gdp", None,
         "Economy", "gdp", "compound_boost", 0, ">", "tech_gdp_boost", 0, 365, None, None, None,
         "same_entity", 15, False, "Griliches: R&D elasticity for GDP growth"),

        (7, "digital_infra_boosts_gdp", "cross_domain", "Technology", "digital_infrastructure", None, None,
         "Economy", "gdp", "proportional_boost", 0, ">", "digital_infra_boost", 0, 365, None, None, None,
         "same_entity", 16, False, "World Bank: broadband-growth link"),

        (8, "high_rates_drag_gdp", "cross_domain", "Finance", "interest_rate", None, None,
         "Economy", "gdp", "linear_drag", 0.01, ">", "interest_rate_gdp_drag", 0, 365, None, None, None,
         "same_entity", 17, False, "IS-LM: real rate above neutral drags GDP"),

        (9, "climate_risk_drags_gdp", "cross_domain", "Climate", "disaster_risk", None, None,
         "Economy", "gdp", "proportional_boost", 0, ">", "climate_gdp_drag", 0, 365, None, None, None,
         "same_entity", 18, False, "DICE: disaster risk reduces GDP"),

        (10, "corruption_drags_gdp", "cross_domain", "Regulatory", "corruption_index", None, None,
         "Economy", "gdp", "linear_drag", 0, "<", "corruption_gdp_drag", 0.5, 365, None, None, None,
         "same_entity", 19, False, "Mauro: corruption below 0.5 drags GDP"),

        (11, "business_freedom_boosts_gdp", "cross_domain", "Regulatory", "business_freedom", None, None,
         "Economy", "gdp", "proportional_boost", 0, ">", "business_freedom_boost", 0, 365, None, None, None,
         "same_entity", 20, False, "Heritage Foundation: business freedom boosts GDP"),

        (12, "population_growth_boosts_gdp", "cross_domain", "Demographics", "growth_rate", None, None,
         "Economy", "gdp", "proportional_boost", 0, ">", "population_gdp_boost", 0, 365, None, None, None,
         "same_entity", 21, False, "Solow: labor force growth effect"),

        (13, "aging_drags_gdp", "cross_domain", "Demographics", "median_age", None, None,
         "Economy", "gdp", "linear_drag", 40, ">", "aging_gdp_drag", 0, 365, None, None, None,
         "same_entity", 22, False, "UN: aging population (>40) drags GDP"),

        # Economics internal
        (14, "baseline_gdp_growth", "internal", "Economy", "gdp", None, None,
         "Economy", "gdp", "self_growth", 0, ">", None, 0.02, 365, None, None, None,
         "same_entity", 1, False, "Baseline 2% annual GDP growth"),

        # Social continuous effects
        (20, "unemployment_drives_unrest", "cross_domain", "Economy", "unemployment", None, None,
         "Social", "unrest_level", "linear_pressure", 0.05, ">", "unemployment_unrest", 0, 365, None, 0.0, 1.0,
         "same_entity", 30, False, "Unemployment above 5% increases unrest"),

        (21, "inflation_drives_unrest", "cross_domain", "Economy", "inflation", None, None,
         "Social", "unrest_level", "linear_pressure", 0.10, ">", "inflation_unrest", 0, 365, None, 0.0, 1.0,
         "same_entity", 31, False, "Inflation above 10% increases unrest"),

        (22, "disinformation_erodes_trust", "cross_domain", "Media", "disinformation_level", None, None,
         "Social", "public_trust", "pressure", 0, ">", "disinformation_trust", 0, 1, None, 0.0, 1.0,
         "same_entity", 32, False, "Disinformation erodes public trust"),

        (23, "stock_market_trust", "cross_domain", "Finance", "stock_market_index", None, None,
         "Social", "public_trust", "linear_pressure", 1.0, ">", "stock_market_trust", 0, 365, None, 0.0, 1.0,
         "same_entity", 33, False, "Stock market above baseline increases trust"),

        (24, "unrest_natural_decay", "decay", "Social", "unrest_level", None, None,
         "Social", "unrest_level", "decay", 0, ">", None, 0.005, 14, 0.0, 0.0, 1.0,
         "same_entity", 50, False, "Natural unrest decay"),

        # Finance continuous
        (30, "exchange_rate_pressure", "cross_domain", "Economy", "trade_balance", None, None,
         "Finance", "exchange_rate_index", "pressure", 0, "<", "exchange_rate_pressure", 0, 365, None, 0.01, None,
         "same_entity", 40, False, "Trade deficit weakens currency"),

        # Military continuous
        (40, "tech_boosts_military", "cross_domain", "Technology", "innovation_index", None, None,
         "Military", "strength", "pressure", 0, ">", "tech_military_boost", 0, 1, None, 0.0, 1.0,
         "same_entity", 45, False, "Tech innovation boosts military strength"),

        # Climate continuous
        (50, "renewables_reduce_emissions", "cross_domain", "Energy", "renewable_share", None, None,
         "Climate", "co2_emissions", "multiplicative", 0, ">", "renewable_emission_reduction", 0, 90, None, None, None,
         "same_entity", 46, False, "Renewable energy reduces CO2 emissions"),
    ]

    for r in rules:
        con.execute("""
            INSERT INTO rules (id, name, category, source_component, source_field,
                source_field_2, source_component_2, target_component, target_field,
                effect_type, threshold, operator, coefficient_name, magnitude, period,
                floor_value, min_value, max_value, scope, execution_order, enabled, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
        """, list(r))

    # 3. Event rules
    event_rules = [
        # Pandemic
        (1, "pandemic", "Economy", "gdp", "shock_multiply", None, -0.05,
         "source_only", None, None, None, None, False, "Pandemic GDP shock on source"),
        (2, "pandemic", "Economy", "gdp", "shock_multiply", None, -0.015,
         "all_except_source", None, None, None, None, False, "Pandemic 30% ripple to others"),
        (3, "pandemic", "Social", "unrest_level", "shock_add", None, 0.15,
         "source_only", None, None, 0.0, 1.0, False, "Pandemic unrest on source"),
        (4, "pandemic", "Social", "unrest_level", "shock_add", None, 0.05,
         "all_except_source", None, None, 0.0, 1.0, False, "Pandemic unrest ripple"),

        # Financial crisis
        (10, "financial_crisis", "Economy", "gdp", "shock_multiply", None, -0.03,
         "source_only", "severity", '{"mild": -0.01, "moderate": -0.03, "severe": -0.05, "extreme": -0.10}',
         None, None, False, "Financial crisis GDP shock"),

        # Economic crisis cascade
        (20, "economic_crisis", "Social", "unrest_level", "shock_add", None, 0.2,
         "source_only", None, None, 0.0, 1.0, False, "Economic crisis increases unrest"),
        (21, "economic_crisis", "Social", "public_trust", "shock_add", None, -0.15,
         "source_only", None, None, 0.0, 1.0, False, "Economic crisis erodes trust"),
        (22, "economic_crisis", "Finance", "stock_market_index", "shock_multiply", None, -0.15,
         "source_only", None, None, 0.01, None, False, "Economic crisis crashes stock market"),

        # Coup
        (30, "coup", "Social", "stability_index", "shock_add", None, -0.4,
         "source_only", None, None, 0.0, 1.0, False, "Coup crashes stability"),
        (31, "coup", "Social", "unrest_level", "shock_add", None, 0.3,
         "source_only", None, None, 0.0, 1.0, False, "Coup increases unrest"),
        (32, "coup", "Social", "public_trust", "shock_add", None, -0.3,
         "source_only", None, None, 0.0, 1.0, False, "Coup destroys trust"),
        (33, "coup", "Military", "active_conflicts", "shock_add", None, 1,
         "source_only", None, None, 0, None, False, "Coup starts conflict"),

        # Regime change
        (40, "regime_change", "Social", "stability_index", "shock_add", None, -0.2,
         "source_only", None, None, 0.0, 1.0, False, "Regime change reduces stability"),
        (41, "regime_change", "Social", "public_trust", "shock_set", None, 0.3,
         "source_only", None, None, 0.0, 1.0, False, "Regime change resets trust"),

        # Social media trend
        (50, "social_media_trend", "Social", "unrest_level", "shock_add", None, 0.025,
         "source_only", None, None, 0.0, 1.0, False, "Social media trend increases unrest"),
        (51, "social_media_trend", "Media", "disinformation_level", "shock_add", None, 0.08,
         "source_only", None, None, 0.0, 1.0, False, "Social media trend increases disinformation"),

        # Protest
        (60, "protest", "Social", "unrest_level", "shock_add", None, 0.1,
         "source_only", None, None, 0.0, 1.0, False, "Protest increases unrest"),
        (61, "protest", "Social", "public_trust", "shock_add", None, -0.05,
         "source_only", None, None, 0.0, 1.0, False, "Protest erodes trust"),
        (62, "protest", "Media", "disinformation_level", "shock_add", None, 0.05,
         "source_only", None, None, 0.0, 1.0, False, "Protest increases disinformation"),

        # Crackdown
        (70, "crackdown", "Social", "unrest_level", "shock_add", None, -0.15,
         "source_only", None, None, 0.0, 1.0, False, "Crackdown suppresses unrest"),
        (71, "crackdown", "Social", "public_trust", "shock_add", None, -0.10,
         "source_only", None, None, 0.0, 1.0, False, "Crackdown costs trust"),

        # Currency crisis
        (80, "currency_crisis", "Economy", "inflation", "shock_add", None, 0.05,
         "source_only", None, None, None, None, False, "Currency crisis spikes inflation"),
        (81, "currency_crisis", "Social", "unrest_level", "shock_add", None, 0.15,
         "source_only", None, None, 0.0, 1.0, False, "Currency crisis drives unrest"),

        # Energy crisis
        (90, "energy_crisis", "Economy", "inflation", "shock_add", None, 0.03,
         "source_only", None, None, None, None, False, "Energy crisis drives inflation"),
        (91, "energy_crisis", "Social", "unrest_level", "shock_add", None, 0.10,
         "source_only", None, None, 0.0, 1.0, False, "Energy crisis drives unrest"),

        # Natural disaster
        (100, "natural_disaster", "Economy", "gdp", "shock_multiply", None, -0.01,
         "source_only", None, None, None, None, False, "Natural disaster 1% GDP hit"),
        (101, "natural_disaster", "Demographics", "population", "shock_multiply", None, -0.001,
         "source_only", None, None, None, None, False, "Natural disaster 0.1% casualty"),

        # Corruption crisis
        (110, "corruption_crisis", "Social", "public_trust", "shock_add", None, -0.15,
         "source_only", None, None, 0.0, 1.0, False, "Corruption crisis destroys trust"),
        (111, "corruption_crisis", "Social", "unrest_level", "shock_add", None, 0.10,
         "source_only", None, None, 0.0, 1.0, False, "Corruption crisis drives unrest"),

        # Infrastructure investment
        (120, "infrastructure_investment", "Economy", "gdp", "shock_add", None, 0,
         "source_only", None, None, None, None, False, "Infrastructure boosts GDP"),

        # Trade war
        (130, "trade_war", "Economy", "inflation", "shock_add", None, 0.02,
         "source_only", None, None, None, None, False, "Trade war increases inflation"),

        # Rate hike/cut
        (140, "rate_hike", "Finance", "interest_rate", "shock_add", None, 0.0025,
         "source_only", None, None, -0.01, 0.50, False, "Rate hike"),
        (141, "rate_cut", "Finance", "interest_rate", "shock_add", None, -0.0025,
         "source_only", None, None, -0.01, 0.50, False, "Rate cut"),

        # Market crash
        (150, "market_crash", "Finance", "stock_market_index", "shock_multiply", None, -0.20,
         "source_only", None, None, 0.01, None, False, "Market crash 20% drop"),

        # Climate agreement
        (160, "climate_agreement", "Climate", "green_policy_score", "shock_add", None, 0.1,
         "source_only", None, None, 0.0, 1.0, False, "Climate agreement boosts green policy"),
    ]

    for er in event_rules:
        con.execute("""
            INSERT INTO event_rules (id, event_type, target_component, target_field,
                effect_type, coefficient_name, magnitude, scope, severity_key,
                magnitude_map, min_value, max_value, enabled, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
        """, list(er))

    # 4. Threshold rules
    threshold_rules = [
        (1, "protest_from_unrest", "Social", "unrest_level", ">", 0.7,
         None, None, None, None, "AND", "protest", 7, False, "High unrest triggers protest"),
        (2, "social_crisis_from_instability", "Social", "stability_index", "<", 0.2,
         None, None, None, None, "AND", "social_crisis", 30, False, "Very low stability triggers crisis"),
        (3, "economic_crisis_unemployment", "Economy", "unemployment", ">", 0.25,
         None, None, None, None, "AND", "economic_crisis", 30, False, "Very high unemployment triggers crisis"),
        (4, "energy_crisis_price", "Energy", "energy_price_index", ">", 3.0,
         None, None, None, None, "AND", "energy_crisis", 30, False, "Very high energy prices trigger crisis"),
        (5, "corruption_crisis", "Regulatory", "corruption_index", "<", 0.2,
         None, None, None, None, "AND", "corruption_crisis", 30, False, "Very low corruption index triggers crisis"),
        (6, "information_crisis", "Media", "disinformation_level", ">", 0.8,
         None, None, None, None, "AND", "information_crisis", 30, False, "Very high disinformation triggers crisis"),
        (7, "military_crisis_readiness", "Military", "readiness", "<", 0.3,
         "Military", None, None, None, "AND", "military_crisis", 30, False, "Low readiness during conflict"),
        (8, "stock_market_crash_trigger", "Finance", "stock_market_index", "<", 0.5,
         None, None, None, None, "AND", "market_crash", 30, False, "Stock market below 0.5 triggers crash"),
    ]

    for tr in threshold_rules:
        con.execute("""
            INSERT INTO threshold_rules (id, name, source_component, source_field,
                operator, threshold, source_field_2, source_component_2, operator_2,
                threshold_2, condition_logic, emit_event, cooldown_days, enabled, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
        """, list(tr))

    # Count what was inserted
    rules_count = con.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
    event_count = con.execute("SELECT COUNT(*) FROM event_rules").fetchone()[0]
    threshold_count = con.execute("SELECT COUNT(*) FROM threshold_rules").fetchone()[0]
    coeff_count = con.execute("SELECT COUNT(*) FROM coefficients").fetchone()[0]

    con.close()

    print(f"Populated database:")
    print(f"  {coeff_count} coefficients")
    print(f"  {rules_count} continuous rules")
    print(f"  {event_count} event rules")
    print(f"  {threshold_count} threshold rules")
    print(f"  All rules disabled (enable during migration)")


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "data/simulation.duckdb"
    populate(path)
