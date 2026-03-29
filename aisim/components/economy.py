from dataclasses import dataclass


@dataclass
class Economy:
    gdp: float
    inflation: float
    unemployment: float
    trade_balance: float
    debt_to_gdp: float


ECONOMY_BOUNDS: dict[str, tuple[float, float]] = {
    "gdp": (0, 200e12),
    "inflation": (-0.5, 10.0),
    "unemployment": (0.0, 1.0),
    "trade_balance": (-50e12, 50e12),
    "debt_to_gdp": (0.0, 10.0),
}
