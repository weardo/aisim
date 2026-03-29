from dataclasses import dataclass


@dataclass
class Technology:
    innovation_index: float       # 0.0-1.0, overall tech capability
    rd_spending_gdp: float        # R&D spending as fraction of GDP
    digital_infrastructure: float  # 0.0-1.0, internet/broadband/AI readiness
    tech_workforce_ratio: float   # fraction of workforce in tech/STEM


TECHNOLOGY_BOUNDS: dict[str, tuple[float, float]] = {
    "innovation_index": (0.0, 1.0),
    "rd_spending_gdp": (0.0, 0.15),
    "digital_infrastructure": (0.0, 1.0),
    "tech_workforce_ratio": (0.0, 0.5),
}
