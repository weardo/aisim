from __future__ import annotations

import random
from dataclasses import dataclass, field

from aisim.components.economy import Economy
from aisim.world import World


@dataclass
class SensitivityReport:
    parameter: str
    n_runs: int
    perturbation: float
    outcomes: list[dict[str, float]] = field(default_factory=list)
    outcome_range: tuple[float, float] = (0.0, 0.0)
    variance: float = 0.0
    sensitive: bool = False

    def summary(self) -> str:
        lines = [
            f"Sensitivity: {self.parameter}",
            f"  Runs: {self.n_runs}, Perturbation: +/-{self.perturbation:.0%}",
            f"  Outcome range: {self.outcome_range[0]:.2e} -- {self.outcome_range[1]:.2e}",
            f"  Variance: {self.variance:.2e}",
            f"  Sensitive: {self.sensitive}",
        ]
        return "\n".join(lines)


def sensitivity_analysis(
    scenario_path: str,
    parameter: str,
    n_runs: int = 20,
    perturbation: float = 0.1,
    ticks: int = 365,
    target_entity: str | None = None,
    target_field: str = "gdp",
) -> SensitivityReport:
    entity_name, comp_field = parameter.split(".", 1)
    outcomes: list[dict[str, float]] = []

    for i in range(n_runs):
        world = World.from_scenario(scenario_path)
        world.quiet = True
        world.scenario.duration_ticks = ticks

        eid = world.registry.id_of(entity_name)
        _apply_perturbation(world, eid, comp_field, perturbation)

        world.run()

        measure_name = target_entity or entity_name
        measure_id = world.registry.id_of(measure_name)
        econ = world.state.get_component(measure_id, Economy)
        outcome = {"gdp": econ.gdp if econ else 0.0}
        outcomes.append(outcome)

    gdp_values = [o["gdp"] for o in outcomes]
    mean = sum(gdp_values) / len(gdp_values) if gdp_values else 0
    variance = sum((v - mean) ** 2 for v in gdp_values) / len(gdp_values) if gdp_values else 0
    lo = min(gdp_values) if gdp_values else 0
    hi = max(gdp_values) if gdp_values else 0

    return SensitivityReport(
        parameter=parameter,
        n_runs=n_runs,
        perturbation=perturbation,
        outcomes=outcomes,
        outcome_range=(lo, hi),
        variance=variance,
        sensitive=variance > (mean * 0.01) ** 2 if mean else False,
    )


def _apply_perturbation(world: World, eid: int, comp_field: str, perturbation: float) -> None:
    parts = comp_field.split(".")
    if len(parts) != 2:
        return
    comp_name, field_name = parts

    from aisim.components.behavior import BehaviorProfile
    from aisim.components.economy import Economy
    from aisim.components.diplomacy import Diplomacy
    from aisim.components.military import Military
    from aisim.components.demographics import Demographics
    from aisim.components.energy import Energy
    from aisim.components.climate import Climate
    from aisim.components.social import Social
    from aisim.components.media import Media
    from aisim.components.regulatory import Regulatory
    from aisim.components.finance import Finance

    comp_map = {
        "behavior": BehaviorProfile, "economy": Economy, "diplomacy": Diplomacy,
        "military": Military, "demographics": Demographics,
        "energy": Energy, "climate": Climate, "social": Social,
        "media": Media, "regulatory": Regulatory, "finance": Finance,
    }
    comp_type = comp_map.get(comp_name)
    if comp_type is None:
        return

    comp = world.state.get_component(eid, comp_type)
    if comp is None:
        return

    current = getattr(comp, field_name, None)
    if current is None or not isinstance(current, (int, float)):
        return

    factor = 1.0 + random.uniform(-perturbation, perturbation)
    new_val = current * factor
    if comp_name == "behavior":
        new_val = max(0.0, min(1.0, new_val))
    setattr(comp, field_name, new_val)
