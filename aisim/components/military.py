from dataclasses import dataclass, field


@dataclass
class Military:
    strength: float          # 0.0 - 1.0 normalized
    readiness: float         # 0.0 - 1.0
    spending_gdp_ratio: float  # military spending as fraction of GDP
    active_conflicts: int
    nuclear_capable: bool

MILITARY_BOUNDS: dict[str, tuple[float, float]] = {
    "strength": (0.0, 1.0),
    "readiness": (0.0, 1.0),
    "spending_gdp_ratio": (0.0, 0.5),
    "active_conflicts": (0, 20),
}
