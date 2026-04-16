"""End-to-end temporal reconstruction test.

Runs a real scenario that fires sanction events, then verifies:
  - Checkpoints are written at regular intervals
  - state_at(pre-sanction tick) shows pre-mutation edge values
  - state_at(post-sanction tick) shows post-mutation edge values
  - explain_edge traces the mutation back to the sanction event
"""

from __future__ import annotations

from aisim.world import World


def test_state_at_past_tick_shows_pre_sanction_state():
    """Run sanctions_cascade.yaml. Find a TRADES_WITH volume update
    caused by a sanction, then verify state_at reconstructs both the
    pre-update and post-update edge state."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 100
    w.run()

    # Find a TRADES_WITH volume update between ticks 30-50 (where sanctions fire)
    result = w.graph._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.edge_type = 'TRADES_WITH' AND m.action = 'update' "
        "AND m.field = 'volume' AND m.tick >= 30 AND m.tick <= 50 "
        "RETURN m.source_eid, m.target_eid, m.tick, "
        "m.old_value, m.new_value LIMIT 1"
    )
    assert result.has_next(), (
        "Expected at least one TRADES_WITH volume update in tick range 30-50"
    )
    row = result.get_next()
    src_eid, tgt_eid, _mutation_tick, old_volume, new_volume = row

    # State BEFORE the mutation — at tick 25 (before any sanction fires)
    pre_view = w.graph.state_at(tick=25.0, checkpoint_dir=w._checkpoint_dir)
    try:
        result = pre_view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE a.eid = $src AND b.eid = $tgt "
            "RETURN r.volume",
            {"src": int(src_eid), "tgt": int(tgt_eid)},
        )
        if result.has_next():
            pre_volume = float(result.get_next()[0])
            # The pre-sanction volume must match the logged old_value.
            assert pre_volume == old_volume, (
                f"state_at(25) shows volume={pre_volume}, "
                f"expected {old_volume} (the mutation's old_value)"
            )
    finally:
        pre_view.close()

    # State AFTER the mutation — at tick 50
    post_view = w.graph.state_at(tick=50.0, checkpoint_dir=w._checkpoint_dir)
    try:
        result = post_view._conn.execute(
            "MATCH (a:Entity)-[r:TRADES_WITH]->(b:Entity) "
            "WHERE a.eid = $src AND b.eid = $tgt "
            "RETURN r.volume",
            {"src": int(src_eid), "tgt": int(tgt_eid)},
        )
        assert result.has_next()
        post_volume = float(result.get_next()[0])
        assert post_volume == new_volume, (
            f"state_at(50) shows volume={post_volume}, expected {new_volume}"
        )
    finally:
        post_view.close()

    w.cleanup()


def test_edge_history_traces_sanction_story():
    """Run sanctions_cascade, pick a TRADES_WITH edge that was sanctioned,
    and verify explain_edge surfaces the sanction_imposed event."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 60
    w.run()

    # Find any TRADES_WITH update mutation tied to a non-null event_id
    result = w.graph._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.edge_type = 'TRADES_WITH' AND m.action = 'update' "
        "AND m.event_id IS NOT NULL "
        "RETURN m.source_eid, m.target_eid LIMIT 1"
    )
    assert result.has_next(), (
        "Expected at least one TRADES_WITH update with event_id"
    )
    row = result.get_next()
    src, tgt = int(row[0]), int(row[1])

    # explain_edge joins mutation log with the causing Event node
    story = w.graph.explain_edge(src, tgt, "TRADES_WITH")
    assert any(s["event_type"] == "sanction_imposed" for s in story), (
        f"Expected a sanction_imposed entry in edge story, got {story}"
    )

    w.cleanup()


def test_checkpoints_written_during_run():
    """World.run() writes checkpoint Parquet files to its checkpoint dir
    at 30-tick intervals."""
    import os

    w = World.from_scenario("scenarios/baseline.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 90
    w.run()

    files = os.listdir(w._checkpoint_dir)
    parquets = [f for f in files if f.endswith(".parquet")]
    # Expect checkpoints at ticks 30, 60, 90
    assert len(parquets) >= 3, (
        f"Expected >= 3 checkpoint files, got {len(parquets)}: {parquets}"
    )
    w.cleanup()
