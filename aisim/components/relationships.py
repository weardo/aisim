from dataclasses import dataclass


@dataclass
class TradeRelationship:
    parties: list[int]
    volume: float
    tariff_rate: float
    dependency_score: float
