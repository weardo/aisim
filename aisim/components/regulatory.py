from dataclasses import dataclass


@dataclass
class Regulatory:
    business_freedom: float      # 0.0-1.0 (1.0 = minimal regulation)
    trade_openness: float        # 0.0-1.0
    regulatory_quality: float    # 0.0-1.0 (effectiveness of regulation)
    corruption_index: float      # 0.0-1.0 (0=corrupt, 1=clean)


REGULATORY_BOUNDS: dict[str, tuple[float, float]] = {
    "business_freedom": (0.0, 1.0),
    "trade_openness": (0.0, 1.0),
    "regulatory_quality": (0.0, 1.0),
    "corruption_index": (0.0, 1.0),
}
