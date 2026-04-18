from __future__ import annotations

import pytest

from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.evolution.structural_mutator import StructuralMutator


def _sanction_event(source_eid=0, target_eid=1, goldstein=-6.0, num_mentions=10):
    return SimEvent(
        time=15.0, priority=1, event_type="sanction_imposed",
        source=source_eid, target=target_eid,
        payload={
            "goldstein_scale": goldstein,
            "num_mentions": num_mentions,
            "cameo_code": "172",
            "gdelt_source": True,
        },
        caused_by=[], origin="gdelt",
    )


def _seed_graph():
    g = GraphStore.create_temp(prefix="aisim_sm_")
    g.add_entity(0, "A", "country")
    g.add_entity(1, "B", "country")
    return g


def test_sanction_event_creates_sanctions_edge():
    g = _seed_graph()
    try:
        mutator = StructuralMutator()
        changes = mutator.apply(_sanction_event(), g, world_state=None,
                                tick=15.0, event_id=42)
        assert g.has_edge("SANCTIONS", 0, 1)
        assert len(changes) >= 1
        assert any(c.field == "weight" for c in changes) or any(
            c.field.endswith(".created") for c in changes
        )
    finally:
        g.close()


def test_sanction_event_increments_existing_edge():
    g = _seed_graph()
    try:
        # Pre-seed a SANCTIONS edge
        g.add_edge("SANCTIONS", 0, 1, {
            "severity": "moderate", "target_sectors": "", "weight": 0.2,
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        mutator = StructuralMutator()
        mutator.apply(_sanction_event(goldstein=-8.0), g, world_state=None,
                      tick=20.0, event_id=43)
        # Weight should be > original 0.2 now
        result = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:SANCTIONS]->(:Entity {eid:1}) "
            "RETURN r.weight"
        )
        assert result.has_next()
        weight = float(result.get_next()[0])
        assert weight > 0.2
    finally:
        g.close()


def test_material_conflict_increases_rivals_tension_and_decreases_trade():
    g = _seed_graph()
    try:
        g.add_edge("TRADES_WITH", 0, 1, {
            "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.5,
            "weight": 0.5, "transfer_fn": "linear", "sectors": "",
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)
        g.add_edge("RIVALS", 0, 1, {
            "tension": 0.3, "weight": 0.3, "immutable": False,
            "created_tick": 0.0, "updated_tick": 0.0,
        }, tick=0.0)

        mutator = StructuralMutator()
        event = SimEvent(
            time=10.0, priority=1, event_type="military_buildup",
            source=0, target=1,
            payload={"goldstein_scale": -8.0, "num_mentions": 30,
                     "cameo_code": "190"},
            caused_by=[], origin="gdelt",
        )
        mutator.apply(event, g, world_state=None, tick=10.0, event_id=7)

        # RIVALS tension increased
        r = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:RIVALS]->(:Entity {eid:1}) "
            "RETURN r.tension"
        )
        assert float(r.get_next()[0]) > 0.3
        # TRADES_WITH volume decreased
        t = g._conn.execute(
            "MATCH (:Entity {eid:0})-[r:TRADES_WITH]->(:Entity {eid:1}) "
            "RETURN r.volume"
        )
        assert float(t.get_next()[0]) < 100.0
    finally:
        g.close()


def test_goldstein_scales_magnitude():
    g1 = _seed_graph()
    g2 = _seed_graph()
    try:
        mutator = StructuralMutator()
        mutator.apply(_sanction_event(goldstein=-2.0), g1, world_state=None,
                      tick=10.0, event_id=1)
        mutator.apply(_sanction_event(goldstein=-10.0), g2, world_state=None,
                      tick=10.0, event_id=2)
        w1 = float(g1._conn.execute(
            "MATCH ()-[r:SANCTIONS]->() RETURN r.weight"
        ).get_next()[0])
        w2 = float(g2._conn.execute(
            "MATCH ()-[r:SANCTIONS]->() RETURN r.weight"
        ).get_next()[0])
        # Stronger goldstein → larger magnitude
        assert w2 > w1
    finally:
        g1.close(); g2.close()


def test_unresolved_entity_skips_mutation():
    g = _seed_graph()
    try:
        mutator = StructuralMutator()
        event = _sanction_event(source_eid=None, target_eid=1)
        changes = mutator.apply(event, g, world_state=None,
                                tick=10.0, event_id=99)
        # Expect silent no-op: no edge created, no state changes
        assert changes == []
        assert not g.has_edge("SANCTIONS", 0, 1)
    finally:
        g.close()
