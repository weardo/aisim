from dataclasses import dataclass


@dataclass
class Energy:
    oil_production: float        # barrels per day
    oil_reserves: float          # barrels remaining
    renewable_share: float       # 0.0-1.0 fraction of energy from renewables
    energy_independence: float   # 0.0-1.0 (1.0 = fully self-sufficient)
    energy_price_index: float    # 1.0 = baseline, >1 = expensive


ENERGY_BOUNDS: dict[str, tuple[float, float]] = {
    "oil_production": (0, 20e6),
    "renewable_share": (0.0, 1.0),
    "energy_independence": (0.0, 1.0),
    "energy_price_index": (0.1, 10.0),
}
