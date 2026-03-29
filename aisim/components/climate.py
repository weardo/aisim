from dataclasses import dataclass


@dataclass
class Climate:
    co2_emissions: float          # metric tons per year
    temperature_anomaly: float    # degrees C above pre-industrial baseline
    disaster_risk: float          # 0.0-1.0 probability of extreme weather event
    green_policy_score: float     # 0.0-1.0 strength of environmental policy


CLIMATE_BOUNDS: dict[str, tuple[float, float]] = {
    "co2_emissions": (0, 20e9),
    "temperature_anomaly": (0.0, 5.0),
    "disaster_risk": (0.0, 1.0),
    "green_policy_score": (0.0, 1.0),
}
