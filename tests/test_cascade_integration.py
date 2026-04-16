"""Phase 3 end-to-end cascade integration: running sanctions_cascade.yaml
must produce AFFECTS edges with hop_depth >= 1 in the Kuzu graph (i.e.
the ConsequenceEngine actually discovers multi-hop consequences).
"""

from __future__ import annotations

from aisim.world import World


def test_sanctions_cascade_produces_multi_hop_affects_edges():
    """Running sanctions_cascade.yaml leaves AFFECTS edges with
    hop_depth >= 1 in Kuzu — proof that the cascade actually fired.
    """
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 100  # enough to fire all sanctions
    w.run()

    # At least one AFFECTS edge with hop_depth >= 1 must exist
    result = w.graph._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
        "WHERE a.hop_depth >= 1 "
        "RETURN COUNT(a)"
    )
    n = result.get_next()[0]
    assert n >= 1, (
        f"Expected at least one multi-hop AFFECTS edge, got {n}. "
        "ConsequenceEngine may not be wired to the main loop."
    )

    # Find any nation that was reached via TRADES_WITH propagation
    result = w.graph._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) "
        "WHERE a.hop_depth >= 1 AND a.component = 'Economy' "
        "RETURN DISTINCT x.name"
    )
    affected_downstream = []
    while result.has_next():
        affected_downstream.append(result.get_next()[0])
    assert len(affected_downstream) >= 1, (
        f"Cascade did not reach downstream trade partners; "
        f"affected_downstream={affected_downstream}"
    )
    w.cleanup()


def test_consequence_map_summary_has_by_horizon_and_magnitude():
    """Run a short scenario and inspect AFFECTS-derived horizon buckets."""
    w = World.from_scenario("scenarios/sanctions_cascade.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 60
    w.run()

    result = w.graph._conn.execute(
        "MATCH ()-[a:AFFECTS]->() RETURN a.horizon, COUNT(a)"
    )
    by_horizon = {}
    while result.has_next():
        row = result.get_next()
        by_horizon[row[0]] = row[1]
    # At least one horizon bucket populated
    assert any(v > 0 for v in by_horizon.values())
    w.cleanup()
