from dataclasses import dataclass


@dataclass
class Demographics:
    population: float          # total population
    growth_rate: float         # annual growth rate as decimal (0.01 = 1%)
    median_age: float          # years
    urbanization: float        # fraction 0.0-1.0


DEMOGRAPHICS_BOUNDS: dict[str, tuple[float, float]] = {
    "population": (0, 10e9),
    "growth_rate": (-0.05, 0.05),
    "median_age": (15.0, 60.0),
    "urbanization": (0.0, 1.0),
}
