from dataclasses import dataclass, field


@dataclass
class Diplomacy:
    alliances: list[int] = field(default_factory=list)
    rivals: list[int] = field(default_factory=list)
    sanctions_imposed: list[int] = field(default_factory=list)
    sanctions_received: list[int] = field(default_factory=list)
    diplomatic_tension: dict[int, float] = field(default_factory=dict)


DIPLOMACY_BOUNDS: dict[str, tuple[float, float]] = {}
