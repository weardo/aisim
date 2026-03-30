"""Central coefficient registry for cross-domain simulation parameters."""

from __future__ import annotations

from dataclasses import dataclass, fields, asdict
import warnings

import yaml


@dataclass
class Coefficients:
    # Economy <- Military
    military_gdp_drag: float = 0.002
    war_gdp_drag: float = 0.01

    # Economy <- Energy
    energy_inflation_pass: float = 0.003

    # Economy <- Social
    unrest_gdp_drag: float = 0.02
    instability_gdp_drag: float = 0.03

    # Economy <- Technology
    tech_gdp_boost: float = 0.15
    digital_infra_boost: float = 0.001

    # Economy <- Finance
    interest_rate_gdp_drag: float = 0.004

    # Economy <- Climate
    climate_gdp_drag: float = 0.005

    # Economy <- Regulatory
    corruption_gdp_drag: float = 0.005
    business_freedom_boost: float = 0.005

    # Economy <- Demographics
    population_gdp_boost: float = 0.5
    aging_gdp_drag: float = 0.001

    # Finance <- Economy
    taylor_smoothing: float = 0.95
    exchange_rate_pressure: float = 0.00005

    # Social <- Economy
    unemployment_unrest: float = 0.15
    inflation_unrest: float = 0.10

    # Social <- Media
    disinformation_trust: float = 0.001

    # Social <- Finance
    stock_market_trust: float = 0.05

    # Climate <- Energy
    renewable_emission_reduction: float = 0.003

    # Military <- Technology
    tech_military_boost: float = 0.0001

    # Geopolitics <- Military
    deterrence_decay_bonus: float = 0.005

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    def field_names(self) -> list[str]:
        return [f.name for f in fields(self)]


def save_coefficients(coefficients: Coefficients, path: str) -> None:
    with open(path, "w") as f:
        yaml.dump(coefficients.to_dict(), f, default_flow_style=False, sort_keys=False)


def load_coefficients(path: str) -> Coefficients:
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    valid_fields = {f.name for f in fields(Coefficients)}
    unknown = set(data.keys()) - valid_fields
    if unknown:
        warnings.warn(f"Unknown coefficient names in {path}: {unknown}. Check for typos.")
    return Coefficients(**{k: v for k, v in data.items() if k in valid_fields})
