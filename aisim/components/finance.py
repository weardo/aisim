from dataclasses import dataclass


@dataclass
class Finance:
    interest_rate: float         # central bank rate as decimal (0.05 = 5%)
    exchange_rate_index: float   # 1.0 = baseline, relative to USD
    stock_market_index: float    # 1.0 = baseline
    foreign_reserves: float      # USD


FINANCE_BOUNDS: dict[str, tuple[float, float]] = {
    "interest_rate": (-0.01, 0.50),
    "exchange_rate_index": (0.01, 100.0),
    "stock_market_index": (0.01, 10.0),
    "foreign_reserves": (0, 10e12),
}
