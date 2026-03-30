from dataclasses import dataclass, field


@dataclass
class HistoricalContext:
    """Long-lived historical grievances and relationships that bias simulation behavior.

    These don't change during simulation — they're initial conditions.
    """
    grievances: dict[str, float] = field(default_factory=dict)
    # Target nation name → grievance intensity (0.0-1.0)
    # e.g. {"pakistan": 0.8, "china": 0.3}

    cultural_ties: dict[str, float] = field(default_factory=dict)
    # Target nation → cultural affinity (0.0-1.0)
    # e.g. {"uk": 0.7, "australia": 0.6}

    colonial_legacy: float = 0.0
    # 0.0 = no colonial history, 1.0 = deep colonial impact

    civilizational_bloc: str = ""
    # e.g. "western", "confucian", "islamic", "hindu", "orthodox", "latin_american", "african"
