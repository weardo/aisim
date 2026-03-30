from dataclasses import dataclass


@dataclass
class Corporation:
    corp_type: str          # tech, energy, finance, defense, manufacturing
    headquarters: str       # nation name where HQ is
    revenue: float          # annual revenue USD
    employees: int
    market_cap: float       # USD
    sector: str
    influence_score: float  # 0.0-1.0 how much they influence policy
