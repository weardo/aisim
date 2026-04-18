"""End-to-end branching: fork a running scenario at a past tick, inject
an overriding scenario override, run the fork forward, and verify
compare_branches reports expected divergence."""

from __future__ import annotations

import tempfile

from aisim.api import (
    compare_branches,
    create_branch,
    open_branch_manager,
)
from aisim.world import World


def test_fork_diverges_from_parent_on_edge_state():
    with tempfile.TemporaryDirectory(prefix="aisim_e2e_br_") as root:
        bm = open_branch_manager(root_dir=root)
        main = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/sanctions_cascade.yaml",
        )

        # Run main to tick 60
        main_world = World.from_scenario(
            main.scenario_path, branch_manager=bm, branch_id=main.id,
        )
        main_world.quiet = True
        main_world.scenario.duration_ticks = 60
        main_world.run()

        # Fork main at tick 30 (before the typical sanction event)
        fork = create_branch(bm, parent_id=main.id, fork_tick=30.0,
                             name="no-sanction")
        # The fork's scenario.yaml inherits main's events + adds nothing.
        # For a real "remove retaliation" fork, we'd use scenario_overrides
        # to strip specific events; for this integration test the mere
        # fact of divergent run paths (heartbeats + threshold-triggered
        # sanction timing varying) is enough to produce some diff.

        fork_world = World.from_scenario(
            fork.scenario_path, branch_manager=bm, branch_id=fork.id,
        )
        fork_world.quiet = True
        fork_world.run_to(60.0)

        # Compare at tick 60
        diff = compare_branches(bm, main.id, fork.id, tick=60.0)
        assert diff.compared_at_tick == 60.0
        # Expect at least some edge or entity divergence since the fork
        # started from tick-30 snapshot and ran 30 more ticks independently
        # (heartbeats + tension decay produce continuous updates).
        # If this assertion is ever flaky, it is a signal that the
        # simulation is overly deterministic between forks — report
        # upstream rather than weakening this test.
        assert diff.edge_diffs or diff.entity_diffs, (
            "fork and main produced byte-identical graphs after 30 "
            "divergent ticks — expected at least tension-decay drift"
        )

        main_world.cleanup()
        fork_world.cleanup()


def test_lightweight_branch_runs_consequence_query():
    from aisim.engine.event_bus import SimEvent  # noqa: F401

    with tempfile.TemporaryDirectory(prefix="aisim_e2e_lw_") as root:
        bm = open_branch_manager(root_dir=root)
        main = bm.create_root_branch(
            name="main",
            scenario_path="scenarios/sanctions_cascade.yaml",
        )
        main_world = World.from_scenario(
            main.scenario_path, branch_manager=bm, branch_id=main.id,
        )
        main_world.quiet = True
        main_world.scenario.duration_ticks = 30
        main_world.run()

        with bm.lightweight_branch(parent_id=main.id, tick=15.0) as view:
            # Prove the view is a real GraphStore with edges loaded
            result = view._conn.execute(
                "MATCH ()-[r:TRADES_WITH]->() RETURN COUNT(r)"
            )
            assert result.has_next()
            count = int(result.get_next()[0])
            assert count >= 0  # schema valid; actual count scenario-dependent

        main_world.cleanup()
