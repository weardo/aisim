from dataclasses import dataclass


@dataclass
class Social:
    stability_index: float       # 0.0-1.0 (1.0 = perfectly stable)
    public_trust: float          # 0.0-1.0 trust in government
    inequality_gini: float       # 0.0-1.0 Gini coefficient
    unrest_level: float          # 0.0-1.0 (0=calm, 1=revolution)


SOCIAL_BOUNDS: dict[str, tuple[float, float]] = {
    "stability_index": (0.0, 1.0),
    "public_trust": (0.0, 1.0),
    "inequality_gini": (0.0, 1.0),
    "unrest_level": (0.0, 1.0),
}
