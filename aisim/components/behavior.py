from dataclasses import dataclass


@dataclass
class BehaviorProfile:
    aggression: float
    risk_tolerance: float
    cooperation_bias: float
    economic_priority: float


BEHAVIOR_BOUNDS: dict[str, tuple[float, float]] = {
    "aggression": (0.0, 1.0),
    "risk_tolerance": (0.0, 1.0),
    "cooperation_bias": (0.0, 1.0),
    "economic_priority": (0.0, 1.0),
}
