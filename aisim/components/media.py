from dataclasses import dataclass


@dataclass
class Media:
    press_freedom: float         # 0.0-1.0 (1.0 = fully free)
    disinformation_level: float  # 0.0-1.0
    internet_penetration: float  # 0.0-1.0
    state_media_control: float   # 0.0-1.0


MEDIA_BOUNDS: dict[str, tuple[float, float]] = {
    "press_freedom": (0.0, 1.0),
    "disinformation_level": (0.0, 1.0),
    "internet_penetration": (0.0, 1.0),
    "state_media_control": (0.0, 1.0),
}
