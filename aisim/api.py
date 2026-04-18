"""AISim public Python API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aisim.components.economy import Economy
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
            "economy": Economy, "behavior": BehaviorProfile,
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


# ---------------------------------------------------------------------------
# Phase 5 branching API
# ---------------------------------------------------------------------------

from aisim.engine.branch_manager import Branch, BranchManager, BranchSummary  # noqa: E402
from aisim.engine.branch_diff import BranchDiff  # noqa: E402


def open_branch_manager(root_dir: str) -> BranchManager:
    """Open a BranchManager rooted at root_dir (creates it if missing)."""
    return BranchManager(root_dir=root_dir)


def list_branches(bm: BranchManager) -> list[BranchSummary]:
    """Return a summary list of all branches tracked by *bm*."""
    return bm.list_branches()


def create_branch(
    bm: BranchManager,
    parent_id: str,
    fork_tick: float,
    name: str,
    scenario_overrides: dict | None = None,
) -> Branch:
    """Fork a new branch from *parent_id* at *fork_tick* inside *bm*."""
    return bm.create_branch(
        parent_id=parent_id,
        fork_tick=fork_tick,
        name=name,
        scenario_overrides=scenario_overrides,
    )


def delete_branch(bm: BranchManager, branch_id: str) -> None:
    """Delete the branch identified by *branch_id* from *bm*."""
    bm.delete_branch(branch_id)


def compare_branches(
    bm: BranchManager,
    branch_a_id: str,
    branch_b_id: str,
    tick: float | None = None,
) -> BranchDiff:
    """Return a diff of entity/edge state between two branches at *tick*."""
    return bm.compare_branches(branch_a_id, branch_b_id, tick=tick)


# ---------------------------------------------------------------------------
# Phase 6 evolution loop API
# ---------------------------------------------------------------------------

def match_predictions(world, archive_path: str, current_tick: float | None = None):
    """Match world's pending predictions against archive observations.
    Returns MatchReport."""
    import duckdb
    from aisim.evolution.gdelt_archive import GDELTArchive
    from aisim.evolution.impact_table import ImpactTable
    from aisim.evolution.prediction_matcher import PredictionMatcher, MatchReport

    archive = GDELTArchive(archive_path)
    dates = archive.list_dates()
    if not dates:
        return MatchReport()
    observations = list(archive.read(dates[0], dates[-1]))
    duck = duckdb.connect(":memory:")
    table = ImpactTable(duck_conn=duck)
    matcher = PredictionMatcher(graph=world.graph, impact_table=table)
    tick = current_tick if current_tick is not None else float(
        world.scenario.duration_ticks,
    )
    return matcher.match(observations=observations, current_tick=tick)


def recalibrate(scenario_path: str, archive_path: str, n_calls: int = 25):
    """Run SlowCalibrator against the scenario and archive."""
    import duckdb
    from aisim.evolution.slow_calibrator import SlowCalibrator
    duck = duckdb.connect(":memory:")
    return SlowCalibrator(duck_conn=duck).recalibrate(
        scenario_path=scenario_path,
        archive_path=archive_path,
        n_calls=n_calls,
    )


def evolution_status(duck_conn) -> dict:
    """Report aggregate evolution-loop health from a DuckDB connection
    that has FastLearner + ImpactTable schemas."""
    total_confirmed = duck_conn.execute(
        "SELECT COALESCE(SUM(confirmed), 0) FROM path_signature_counts"
    ).fetchone()[0]
    total_missed = duck_conn.execute(
        "SELECT COALESCE(SUM(missed), 0) FROM path_signature_counts"
    ).fetchone()[0]
    total_counters = 0
    try:
        total_counters = duck_conn.execute(
            "SELECT COUNT(*) FROM match_counters"
        ).fetchone()[0]
    except Exception:
        pass
    return {
        "total_confirmed": int(total_confirmed),
        "total_missed": int(total_missed),
        "learned_counter_rows": int(total_counters),
    }
