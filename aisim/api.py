"""AISim public Python API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aisim.components.economy import Economy
from aisim.components.diplomacy import Diplomacy
from aisim.components.behavior import BehaviorProfile
from aisim.components.military import Military
from aisim.components.demographics import Demographics
from aisim.components.technology import Technology
from aisim.components.energy import Energy
from aisim.components.climate import Climate
from aisim.components.social import Social
from aisim.components.media import Media
from aisim.components.regulatory import Regulatory
from aisim.components.finance import Finance
from aisim.engine.event_bus import StateChange
from aisim.world import World
from aisim.analysis.sensitivity import sensitivity_analysis, SensitivityReport


@dataclass
class EntityResult:
    _world: World
    _entity_id: int
    _name: str

    def field(self, path: str) -> Any:
        comp_name, field_name = path.split(".", 1)
        comp_map = {
            "economy": Economy, "diplomacy": Diplomacy, "behavior": BehaviorProfile,
            "military": Military, "demographics": Demographics, "technology": Technology,
            "energy": Energy, "climate": Climate, "social": Social,
            "media": Media, "regulatory": Regulatory, "finance": Finance,
        }
        comp_type = comp_map.get(comp_name)
        if comp_type is None:
            return None
        comp = self._world.state.get_component(self._entity_id, comp_type)
        if comp is None:
            return None
        return getattr(comp, field_name, None)


class Result:
    def __init__(self, world: World) -> None:
        self._world = world

    @property
    def nation_names(self) -> list[str]:
        return self._world.nation_names

    def entity(self, name: str) -> EntityResult:
        eid = self._world.registry.id_of(name)
        return EntityResult(_world=self._world, _entity_id=eid, _name=name)

    def provenance(self, entity_id: int | None = None, field: str | None = None,
                   n: int = 10) -> list[StateChange]:
        return self._world.provenance.query_recent(entity_id=entity_id, field=field, n=n)


def run(
    scenario_path: str,
    ticks: int | None = None,
    output_path: str | None = None,
    parquet_dir: str | None = None,
    coefficients=None,
) -> Result:
    world = World.from_scenario(scenario_path, output_path=output_path, parquet_dir=parquet_dir, coefficients=coefficients)
    if ticks:
        world.scenario.duration_ticks = ticks
    world.quiet = True
    world.run()
    return Result(world)


def sensitivity(
    scenario_path: str,
    parameter: str,
    n_runs: int = 20,
    perturbation: float = 0.1,
    ticks: int = 365,
) -> SensitivityReport:
    return sensitivity_analysis(
        scenario_path=scenario_path, parameter=parameter,
        n_runs=n_runs, perturbation=perturbation, ticks=ticks,
    )
