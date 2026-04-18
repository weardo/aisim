from __future__ import annotations

import tempfile

import pytest

from aisim.engine.graph_store import GraphStore


@pytest.fixture
def tmp_db_path():
    with tempfile.TemporaryDirectory(prefix="aisim_test_kuzu_") as path:
        yield path


@pytest.fixture
def store(tmp_db_path):
    return GraphStore(tmp_db_path)


@pytest.fixture
def store_with_entities(store):
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    store.add_entity(3, "russia", "nation")
    return store


def test_schema_created(store):
    """All node and edge tables exist after init."""
    tables = store.list_tables()
    assert "Entity" in tables
    assert "TRADES_WITH" in tables
    assert "ALLIED_WITH" in tables
    assert "RIVALS" in tables
    assert "SANCTIONS" in tables
    assert "SUPPLIES" in tables
    assert "CULTURAL_TIES" in tables
    assert "INFLUENCES" in tables
    assert "BORDERS" in tables


# ------------------------------------------------------------------
# Task 2: Entity Node CRUD
# ------------------------------------------------------------------


def test_add_entity(store):
    """add_entity creates a node; get_entity returns correct data."""
    store.add_entity(1, "usa", "nation")
    entity = store.get_entity(1)
    assert entity is not None
    assert entity["eid"] == 1
    assert entity["name"] == "usa"
    assert entity["entity_type"] == "nation"


def test_add_entity_duplicate_raises(store):
    """add_entity raises ValueError when eid already exists."""
    store.add_entity(1, "usa", "nation")
    with pytest.raises(ValueError, match="already exists"):
        store.add_entity(1, "usa_duplicate", "nation")


def test_entity_exists(store):
    """entity_exists returns False before add, True after."""
    assert store.entity_exists(42) is False
    store.add_entity(42, "test", "nation")
    assert store.entity_exists(42) is True


def test_get_entity_nonexistent(store):
    """get_entity returns None for an unknown eid."""
    assert store.get_entity(999) is None


def test_sync_entities_from_registry(store):
    """sync_entities bulk-creates Entity nodes from an EntityRegistry."""
    from aisim.engine.ecs import EntityRegistry

    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")
    reg.register("germany")

    store.sync_entities(reg, entity_type="nation")

    assert store.entity_exists(1)
    assert store.entity_exists(2)
    assert store.entity_exists(3)

    assert store.get_entity(1)["name"] == "usa"
    assert store.get_entity(2)["name"] == "china"
    assert store.get_entity(3)["name"] == "germany"


def test_sync_entities_idempotent(store):
    """sync_entities does not raise when run twice (skip already-existing nodes)."""
    from aisim.engine.ecs import EntityRegistry

    reg = EntityRegistry()
    reg.register("usa")

    store.sync_entities(reg)
    store.sync_entities(reg)  # should not raise


# ------------------------------------------------------------------
# Task 3: Structural Edge CRUD
# ------------------------------------------------------------------

_TRADE_PROPS = {
    "volume": 100.0,
    "tariff_rate": 0.05,
    "dependency_score": 0.7,
    "weight": 0.8,
    "transfer_fn": "linear",
    "sectors": "tech,oil",
    "created_tick": 0.0,
    "updated_tick": 0.0,
}

_RIVALS_PROPS = {
    "tension": 0.6,
    "weight": 0.6,
    "immutable": False,
    "created_tick": 0.0,
    "updated_tick": 0.0,
}


def test_add_trade_edge(store_with_entities):
    """add_edge creates TRADES_WITH; get_edges_from returns correct data."""
    store_with_entities.add_edge("TRADES_WITH", 1, 2, _TRADE_PROPS)
    edges = store_with_entities.get_edges_from(1, "TRADES_WITH")
    assert len(edges) == 1
    e = edges[0]
    assert e["target_eid"] == 2
    assert e["volume"] == pytest.approx(100.0)
    assert e["tariff_rate"] == pytest.approx(0.05)
    assert e["weight"] == pytest.approx(0.8)
    assert e["transfer_fn"] == "linear"


def test_add_rivals_edge(store_with_entities):
    """add_edge creates RIVALS with correct properties."""
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    edges = store_with_entities.get_edges_from(1, "RIVALS")
    assert len(edges) == 1
    e = edges[0]
    assert e["target_eid"] == 2
    assert e["tension"] == pytest.approx(0.6)
    assert e["immutable"] is False


def test_update_edge(store_with_entities):
    """update_edge changes properties on an existing mutable edge."""
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    store_with_entities.update_edge("RIVALS", 1, 2, {"tension": 0.9, "updated_tick": 5.0})
    edges = store_with_entities.get_edges_from(1, "RIVALS")
    assert edges[0]["tension"] == pytest.approx(0.9)


def test_update_immutable_edge_raises(store_with_entities):
    """update_edge raises ValueError when edge has immutable=True."""
    immutable_props = {**_RIVALS_PROPS, "immutable": True}
    store_with_entities.add_edge("RIVALS", 1, 2, immutable_props)
    with pytest.raises(ValueError, match="immutable"):
        store_with_entities.update_edge("RIVALS", 1, 2, {"tension": 0.99})


def test_get_edges_to(store_with_entities):
    """get_edges_to returns all incoming edges to a target entity."""
    store_with_entities.add_edge("TRADES_WITH", 1, 3, _TRADE_PROPS)
    props2 = {**_TRADE_PROPS, "volume": 200.0}
    store_with_entities.add_edge("TRADES_WITH", 2, 3, props2)

    edges = store_with_entities.get_edges_to(3, "TRADES_WITH")
    assert len(edges) == 2
    source_eids = {e["source_eid"] for e in edges}
    assert source_eids == {1, 2}


def test_remove_edge(store_with_entities):
    """remove_edge deletes the edge; get_edges_from returns empty list."""
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    assert store_with_entities.has_edge("RIVALS", 1, 2) is True
    store_with_entities.remove_edge("RIVALS", 1, 2)
    assert store_with_entities.get_edges_from(1, "RIVALS") == []


def test_has_edge(store_with_entities):
    """has_edge returns False before add, True after."""
    assert store_with_entities.has_edge("RIVALS", 1, 2) is False
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    assert store_with_entities.has_edge("RIVALS", 1, 2) is True


# ------------------------------------------------------------------
# Task 4: get_affected and get_upstream
# ------------------------------------------------------------------


def test_get_affected(store_with_entities):
    """get_affected returns downstream trade deps in DependencyGraph format."""
    store_with_entities.add_edge("TRADES_WITH", 1, 2, _TRADE_PROPS)
    props3 = {**_TRADE_PROPS, "weight": 0.5}
    store_with_entities.add_edge("TRADES_WITH", 1, 3, props3)

    affected = store_with_entities.get_affected(1)
    assert len(affected) == 2

    downstream_eids = {a["downstream"] for a in affected}
    assert downstream_eids == {2, 3}

    for a in affected:
        assert a["dep_type"] == "trade_dependency"
        assert a["component_read"] == "Economy.trade_balance"
        assert a["component_write"] == "Economy.gdp"
        assert "weight" in a
        assert "transfer_function" in a


def test_get_upstream(store_with_entities):
    """get_upstream returns incoming trade deps in DependencyGraph format."""
    store_with_entities.add_edge("TRADES_WITH", 1, 3, _TRADE_PROPS)
    props2 = {**_TRADE_PROPS, "weight": 0.4}
    store_with_entities.add_edge("TRADES_WITH", 2, 3, props2)

    upstream = store_with_entities.get_upstream(3)
    assert len(upstream) == 2

    upstream_eids = {u["upstream"] for u in upstream}
    assert upstream_eids == {1, 2}

    for u in upstream:
        assert u["dep_type"] == "trade_dependency"
        assert u["component_read"] == "Economy.trade_balance"
        assert u["component_write"] == "Economy.gdp"
        assert "weight" in u
        assert "transfer_function" in u


def test_get_affected_nonexistent(store_with_entities):
    """get_affected returns [] for an entity with no outgoing trade edges."""
    result = store_with_entities.get_affected(999)
    assert result == []


def test_get_upstream_nonexistent(store_with_entities):
    """get_upstream returns [] for an entity with no incoming trade edges."""
    result = store_with_entities.get_upstream(999)
    assert result == []


# ------------------------------------------------------------------
# Task 5: Sanctions and Tension Query Methods
# ------------------------------------------------------------------

_SANCTION_PROPS = {
    "severity": "high",
    "target_sectors": "oil,finance",
    "weight": 0.9,
    "created_tick": 0.0,
    "updated_tick": 0.0,
}


def test_get_sanctions_received(store_with_entities):
    """get_sanctions_received returns all SANCTIONS edges pointing TO entity."""
    store_with_entities.add_edge("SANCTIONS", 1, 3, _SANCTION_PROPS)
    props2 = {**_SANCTION_PROPS, "severity": "medium", "weight": 0.6}
    store_with_entities.add_edge("SANCTIONS", 2, 3, props2)

    sanctions = store_with_entities.get_sanctions_received(3)
    assert len(sanctions) == 2
    source_eids = {s["source_eid"] for s in sanctions}
    assert source_eids == {1, 2}
    for s in sanctions:
        assert "severity" in s
        assert "target_sectors" in s
        assert "weight" in s


def test_is_sanctioned(store_with_entities):
    """is_sanctioned returns False before any SANCTIONS edge, True after."""
    assert store_with_entities.is_sanctioned(3) is False
    store_with_entities.add_edge("SANCTIONS", 1, 3, _SANCTION_PROPS)
    assert store_with_entities.is_sanctioned(3) is True


def test_get_tension(store_with_entities):
    """get_tension returns 0.0 for no RIVALS edge, correct value after adding."""
    assert store_with_entities.get_tension(1, 2) == pytest.approx(0.0)
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    assert store_with_entities.get_tension(1, 2) == pytest.approx(0.6)


def test_get_all_tensions(store_with_entities):
    """get_all_tensions returns {target_eid: tension} for all RIVALS from eid."""
    props2 = {**_RIVALS_PROPS, "tension": 0.4, "weight": 0.4}
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    store_with_entities.add_edge("RIVALS", 1, 3, props2)

    tensions = store_with_entities.get_all_tensions(1)
    assert tensions == {2: pytest.approx(0.6), 3: pytest.approx(0.4)}


def test_get_rivals(store_with_entities):
    """get_rivals returns all target eids from RIVALS edges."""
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    store_with_entities.add_edge("RIVALS", 1, 3, _RIVALS_PROPS)

    rivals = store_with_entities.get_rivals(1)
    assert set(rivals) == {2, 3}


def test_set_tension_creates(store_with_entities):
    """set_tension creates a new RIVALS edge when none exists."""
    assert store_with_entities.has_edge("RIVALS", 1, 2) is False
    store_with_entities.set_tension(1, 2, 0.7)
    assert store_with_entities.has_edge("RIVALS", 1, 2) is True
    assert store_with_entities.get_tension(1, 2) == pytest.approx(0.7)


def test_set_tension_updates(store_with_entities):
    """set_tension updates tension on an existing RIVALS edge."""
    store_with_entities.add_edge("RIVALS", 1, 2, _RIVALS_PROPS)
    store_with_entities.set_tension(1, 2, 0.95, tick=10.0)
    assert store_with_entities.get_tension(1, 2) == pytest.approx(0.95)


def test_get_sanctions_imposed(store_with_entities):
    """get_sanctions_imposed returns SANCTIONS edges FROM entity."""
    store_with_entities.add_edge("SANCTIONS", 1, 2, _SANCTION_PROPS)
    props3 = {**_SANCTION_PROPS, "severity": "low", "weight": 0.3}
    store_with_entities.add_edge("SANCTIONS", 1, 3, props3)

    imposed = store_with_entities.get_sanctions_imposed(1)
    assert len(imposed) == 2
    target_eids = {s["target_eid"] for s in imposed}
    assert target_eids == {2, 3}
    for s in imposed:
        assert "severity" in s
        assert "target_sectors" in s
        assert "weight" in s


def test_get_all_sanctioned_entities(store_with_entities):
    """get_all_sanctioned_entities returns DISTINCT target eids."""
    store_with_entities.add_edge("SANCTIONS", 1, 3, _SANCTION_PROPS)
    store_with_entities.add_edge("SANCTIONS", 2, 3, _SANCTION_PROPS)

    sanctioned = store_with_entities.get_all_sanctioned_entities()
    assert sanctioned == [3]


# ------------------------------------------------------------------
# Task 6: Sync Verification
# ------------------------------------------------------------------


def test_verify_sync_passes(store):
    """verify_sync does not raise when all registry entities have Kuzu nodes."""
    from aisim.components.economy import Economy
    from aisim.engine.ecs import EntityRegistry, WorldState

    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")

    world = WorldState()
    world.create_entity(
        Economy(gdp=1.0, inflation=0.02, unemployment=0.04,
                trade_balance=0.0, debt_to_gdp=0.5),
        entity_id=1,
    )
    world.create_entity(
        Economy(gdp=0.5, inflation=0.03, unemployment=0.05,
                trade_balance=0.0, debt_to_gdp=0.6),
        entity_id=2,
    )

    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")

    # Should not raise
    store.verify_sync(world, reg)


def test_verify_sync_detects_missing_kuzu_node(store):
    """verify_sync raises AssertionError when a registry entity lacks a Kuzu node."""
    from aisim.components.economy import Economy
    from aisim.engine.ecs import EntityRegistry, WorldState

    reg = EntityRegistry()
    reg.register("usa")
    reg.register("china")

    world = WorldState()
    world.create_entity(
        Economy(gdp=1.0, inflation=0.02, unemployment=0.04,
                trade_balance=0.0, debt_to_gdp=0.5),
        entity_id=1,
    )
    world.create_entity(
        Economy(gdp=0.5, inflation=0.03, unemployment=0.05,
                trade_balance=0.0, debt_to_gdp=0.6),
        entity_id=2,
    )

    # Add 'usa' to Kuzu but NOT 'china'
    store.add_entity(1, "usa", "nation")

    with pytest.raises(AssertionError, match="china"):
        store.verify_sync(world, reg)


# ------------------------------------------------------------------
# Phase 2 Task 1: Event node schema + CRUD
# ------------------------------------------------------------------


def test_event_node_schema_created(store):
    """Event node table exists after init."""
    tables = store.list_tables()
    assert "Event" in tables


def test_create_event(store):
    """Create an Event node, read it back."""
    eid = store.create_event(
        event_type="tariff_imposed",
        tick=30.0,
        severity="heavy",
        source_eid=1, target_eid=2,
        origin="scenario",
        payload='{"sector": "tech"}',
    )
    assert isinstance(eid, int)
    event = store.get_event(eid)
    assert event["event_type"] == "tariff_imposed"
    assert event["tick"] == 30.0
    assert event["origin"] == "scenario"
    assert event["source_eid"] == 1


def test_bulk_create_events(store):
    """Bulk-insert many Event nodes in a single UNWIND query."""
    rows = [
        {"event_type": f"evt_{i}", "tick": float(i), "severity": "light",
         "source_eid": 1, "target_eid": None, "origin": "scheduled",
         "payload": "{}"}
        for i in range(100)
    ]
    ids = store.bulk_create_events(rows)
    assert len(ids) == 100
    # Verify via count
    result = store._conn.execute("MATCH (e:Event) RETURN COUNT(*)")
    assert result.get_next()[0] == 100


def test_create_event_nullable_target(store):
    """target_eid can be None (global events)."""
    eid = store.create_event(
        event_type="pandemic", tick=0.0, severity="heavy",
        source_eid=1, target_eid=None, origin="scenario", payload="{}",
    )
    event = store.get_event(eid)
    assert event["target_eid"] is None


# ------------------------------------------------------------------
# Phase 3 Task 1: Causal edge tables + bulk writers
# ------------------------------------------------------------------


def test_causal_edge_schemas_created(store):
    """AFFECTS, MUTATES, TRIGGERS edge tables exist after init."""
    tables = store.list_tables()
    assert "AFFECTS" in tables
    assert "MUTATES" in tables
    assert "TRIGGERS" in tables


def test_bulk_create_affects(store):
    """Batch-insert AFFECTS edges from Event nodes to Entity nodes."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    eid = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    rows = [
        {"event_id": eid, "target_eid": 2,
         "impact": -0.15, "component": "Economy", "field": "gdp",
         "horizon": "immediate", "confidence": 0.9,
         "hop_depth": 0, "path_signature": "usa-[SANCTIONS]->china"},
        {"event_id": eid, "target_eid": 1,
         "impact": 0.02, "component": "Economy", "field": "gdp",
         "horizon": "medium", "confidence": 0.4,
         "hop_depth": 1, "path_signature": "usa-[SANCTIONS]->china<-[TRADES_WITH]-usa"},
    ]
    store.bulk_create_affects(rows)
    result = store._conn.execute(
        "MATCH (e:Event)-[a:AFFECTS]->(x:Entity) RETURN COUNT(a)"
    )
    assert result.get_next()[0] == 2


def test_bulk_create_mutates(store):
    """Batch-insert MUTATES edges (Event -> Entity, other end of mutated edge)."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    eid = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    rows = [
        {"event_id": eid, "target_eid": 2,
         "edge_type": "TRADES_WITH", "other_eid": 1, "field": "volume",
         "old_value": 500000000000.0, "new_value": 380000000000.0},
    ]
    store.bulk_create_mutates(rows)
    result = store._conn.execute(
        "MATCH (e:Event)-[m:MUTATES]->(x:Entity) RETURN m.edge_type, m.new_value"
    )
    row = result.get_next()
    assert row[0] == "TRADES_WITH"
    assert row[1] == 380000000000.0


def test_bulk_create_triggers(store):
    """Batch-insert TRIGGERS edges between two Event nodes."""
    store.add_entity(1, "usa", "nation")
    store.add_entity(2, "china", "nation")
    parent = store.create_event(
        event_type="tariff_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    child = store.create_event(
        event_type="trade_war", tick=31.0, severity="moderate",
        source_eid=2, target_eid=1, origin="cascade", payload="{}",
    )
    store.bulk_create_triggers([
        {"parent_event_id": parent, "child_event_id": child,
         "delay_ticks": 1.0, "probability": 0.6, "mechanism": "cascade"},
    ])
    result = store._conn.execute(
        "MATCH (p:Event)-[t:TRIGGERS]->(c:Event) "
        "RETURN t.probability, t.mechanism"
    )
    row = result.get_next()
    assert row[0] == 0.6
    assert row[1] == "cascade"


# ------------------------------------------------------------------
# Phase 3 Task 2: cascade_query
# ------------------------------------------------------------------


def test_cascade_query_depth_1(store_with_entities):
    """Single-hop cascade returns direct neighbors."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=1, min_weight=0.05)
    assert len(paths) == 1
    p = paths[0]
    assert p["affected_eid"] == 2
    assert p["depth"] == 1
    assert p["rel_types"] == ["TRADES_WITH"]
    assert p["weights"] == [pytest.approx(0.3)]


def test_cascade_query_depth_2(store_with_entities):
    """Two-hop cascade follows chained edges."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("TRADES_WITH", 2, 3, {
        "volume": 100.0, "tariff_rate": 0.0, "dependency_score": 0.2,
        "weight": 0.2, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=2, min_weight=0.05)
    affected = {p["affected_eid"]: p for p in paths}
    assert 2 in affected and affected[2]["depth"] == 1
    assert 3 in affected and affected[3]["depth"] == 2
    assert affected[3]["rel_types"] == ["TRADES_WITH", "TRADES_WITH"]


def test_cascade_query_respects_min_weight(store_with_entities):
    """Edges below min_weight are skipped."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.01,
        "weight": 0.02, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=1, min_weight=0.05)
    assert paths == []


def test_cascade_query_empty_origin(store_with_entities):
    """An origin with no outgoing edges yields no paths."""
    paths = store_with_entities.cascade_query(
        origin_eid=1, max_depth=3, min_weight=0.0,
    )
    assert paths == []


def test_cascade_query_depth_0_returns_empty(store_with_entities):
    """max_depth=0 returns no paths (nothing to traverse)."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    paths = s.cascade_query(origin_eid=1, max_depth=0, min_weight=0.05)
    assert paths == []


def test_cascade_query_edge_type_filter(store_with_entities):
    """edge_type_filter restricts traversal to specified types."""
    s = store_with_entities
    # Mix of edges: TRADES_WITH and ALLIED_WITH
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("ALLIED_WITH", 1, 3, {
        "alliance_type": "military", "strength": 0.8, "binding": True,
        "weight": 0.8, "created_tick": 0.0, "updated_tick": 0.0,
    })
    # No filter: both edges discovered
    all_paths = s.cascade_query(origin_eid=1, max_depth=1, min_weight=0.05)
    assert {p["affected_eid"] for p in all_paths} == {2, 3}

    # Filter to TRADES_WITH only: only entity 2 discovered
    filtered = s.cascade_query(
        origin_eid=1, max_depth=1, min_weight=0.05,
        edge_type_filter=["TRADES_WITH"],
    )
    assert {p["affected_eid"] for p in filtered} == {2}
    assert filtered[0]["rel_types"] == ["TRADES_WITH"]


def test_cascade_query_edge_type_filter_empty_list(store_with_entities):
    """Empty filter list = match nothing (not 'match everything')."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    # edge_type_filter=[] → empty result (defensive: empty filter = nothing wanted)
    paths = s.cascade_query(
        origin_eid=1, max_depth=1, min_weight=0.05,
        edge_type_filter=[],
    )
    assert paths == []


# ------------------------------------------------------------------
# Phase 4 Task 1: Mutation log node table + bulk writer
# ------------------------------------------------------------------


def test_mutation_log_schema_created(store):
    """Mutation NODE table exists after init."""
    tables = store.list_tables()
    assert "Mutation" in tables


def test_bulk_create_mutations(store):
    """Batch-insert Mutation nodes via UNWIND."""
    rows = [
        {
            "event_id": 42, "edge_type": "TRADES_WITH",
            "source_eid": 1, "target_eid": 2,
            "field": "volume", "old_value": 500.0, "new_value": 380.0,
            "tick": 30.0, "action": "update",
        },
        {
            "event_id": None, "edge_type": "SANCTIONS",
            "source_eid": 1, "target_eid": 3,
            "field": "", "old_value": 0.0, "new_value": 0.0,
            "tick": 45.0, "action": "create",
        },
    ]
    store.bulk_create_mutations(rows)
    result = store._conn.execute("MATCH (m:Mutation) RETURN COUNT(m)")
    assert result.get_next()[0] == 2


def test_mutation_log_stores_event_id_nullable(store):
    """event_id may be None (e.g. bootstrap mutations from CSV loading)."""
    store.bulk_create_mutations([{
        "event_id": None, "edge_type": "TRADES_WITH",
        "source_eid": 1, "target_eid": 2, "field": "volume",
        "old_value": 0.0, "new_value": 100.0,
        "tick": 0.0, "action": "create",
    }])
    result = store._conn.execute(
        "MATCH (m:Mutation) RETURN m.event_id"
    )
    row = result.get_next()
    # Kuzu may return None or empty — assert it's falsy
    assert row[0] is None or row[0] == 0


def test_query_mutations_by_tick_range(store):
    """Mutation log supports tick-range queries (needed for temporal replay)."""
    store.bulk_create_mutations([
        {"event_id": 1, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 100.0, "new_value": 90.0,
         "tick": 10.0, "action": "update"},
        {"event_id": 2, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 90.0, "new_value": 80.0,
         "tick": 20.0, "action": "update"},
        {"event_id": 3, "edge_type": "TRADES_WITH",
         "source_eid": 1, "target_eid": 2, "field": "volume",
         "old_value": 80.0, "new_value": 70.0,
         "tick": 30.0, "action": "update"},
    ])
    result = store._conn.execute(
        "MATCH (m:Mutation) "
        "WHERE m.tick > $lo AND m.tick <= $hi "
        "RETURN m.tick, m.new_value ORDER BY m.tick",
        {"lo": 10.0, "hi": 25.0},
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    assert len(rows) == 1
    assert rows[0][0] == 20.0
    assert rows[0][1] == 80.0


# ------------------------------------------------------------------
# Phase 4 Task 2: edge-mutation methods auto-log to Mutation table
# ------------------------------------------------------------------


def test_add_edge_logs_mutation(store_with_entities):
    """add_edge writes a create-mutation when tick is provided."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=10.0, event_id=99)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'create' "
        "AND m.edge_type = 'TRADES_WITH' RETURN m.tick, m.event_id"
    )
    row = result.get_next()
    assert row[0] == 10.0
    assert row[1] == 99


def test_update_edge_logs_mutation_per_field(store_with_entities):
    """update_edge writes one update-mutation per changed field."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.update_edge("TRADES_WITH", 1, 2, {
        "volume": 380.0, "updated_tick": 30.0,
    }, tick=30.0, event_id=42)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'update' "
        "AND m.edge_type = 'TRADES_WITH' RETURN m.field, m.old_value, m.new_value"
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    by_field = {r[0]: (r[1], r[2]) for r in rows}
    assert "volume" in by_field
    assert by_field["volume"] == (500.0, 380.0)


def test_remove_edge_logs_dissolve(store_with_entities):
    """remove_edge writes a dissolve-mutation."""
    s = store_with_entities
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.5, "weight": 0.5, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.remove_edge("RIVALS", 1, 3, tick=100.0, event_id=77)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'dissolve' "
        "RETURN m.tick, m.event_id, m.edge_type"
    )
    row = result.get_next()
    assert row[0] == 100.0
    assert row[1] == 77
    assert row[2] == "RIVALS"


def test_set_tension_logs_mutation(store_with_entities):
    """set_tension logs either a create or an update depending on pre-state."""
    s = store_with_entities
    s.set_tension(1, 3, 0.5, tick=10.0, event_id=1)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' RETURN m.action"
    )
    actions = []
    while result.has_next():
        actions.append(result.get_next()[0])
    assert "create" in actions
    s.set_tension(1, 3, 0.7, tick=20.0, event_id=2)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' AND m.action = 'update' "
        "RETURN m.old_value, m.new_value"
    )
    rows = []
    while result.has_next():
        rows.append(result.get_next())
    # At least one update-mutation on tension with 0.5 -> 0.7
    tension_updates = [(r[0], r[1]) for r in rows]
    assert (0.5, 0.7) in tension_updates


def test_bulk_add_edges_logs_create_per_row(store_with_entities):
    """bulk_add_edges logs one create-mutation per edge."""
    s = store_with_entities
    rows = [
        {"src": 1, "tgt": 2, "volume": 100.0, "tariff_rate": 0.0,
         "dependency_score": 0.1, "weight": 0.0001,
         "transfer_fn": "linear_dampened", "sectors": "",
         "created_tick": 0.0, "updated_tick": 0.0},
        {"src": 1, "tgt": 3, "volume": 200.0, "tariff_rate": 0.0,
         "dependency_score": 0.2, "weight": 0.0002,
         "transfer_fn": "linear_dampened", "sectors": "",
         "created_tick": 0.0, "updated_tick": 0.0},
    ]
    s.bulk_add_edges("TRADES_WITH", rows, tick=5.0, event_id=None)
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.action = 'create' "
        "AND m.edge_type = 'TRADES_WITH' RETURN COUNT(m)"
    )
    assert result.get_next()[0] == 2


def test_bulk_update_tensions_logs_updates(store_with_entities):
    """bulk_update_tensions logs one update-mutation per updated edge."""
    s = store_with_entities
    s.add_edge("RIVALS", 1, 2, {
        "tension": 0.3, "weight": 0.3, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.add_edge("RIVALS", 1, 3, {
        "tension": 0.4, "weight": 0.4, "immutable": False,
        "created_tick": 0.0, "updated_tick": 0.0,
    })
    s.bulk_update_tensions(
        [(1, 2, 0.5, False), (1, 3, 0.6, False)],
        tick=50.0, event_id=5,
    )
    result = s._conn.execute(
        "MATCH (m:Mutation) WHERE m.edge_type = 'RIVALS' AND m.action = 'update' "
        "RETURN COUNT(m)"
    )
    assert result.get_next()[0] == 2


def test_edge_history_returns_mutations_chronologically(store_with_entities):
    """edge_history returns all mutations touching (source, target, type)
    sorted by tick ascending."""
    s = store_with_entities
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=0.0)
    s.update_edge("TRADES_WITH", 1, 2, {"volume": 380.0, "updated_tick": 30.0},
                  tick=30.0, event_id=1)
    s.update_edge("TRADES_WITH", 1, 2, {"volume": 200.0, "updated_tick": 60.0},
                  tick=60.0, event_id=2)

    history = s.edge_history(1, 2, "TRADES_WITH")
    ticks = [h["tick"] for h in history]
    assert ticks == sorted(ticks)
    updates = [h for h in history
               if h["action"] == "update" and h["field"] == "volume"]
    assert len(updates) == 2
    assert updates[0]["old_value"] == 500.0
    assert updates[0]["new_value"] == 380.0
    assert updates[1]["old_value"] == 380.0
    assert updates[1]["new_value"] == 200.0


def test_explain_edge_joins_mutations_with_events(store_with_entities):
    """explain_edge joins mutation log with Event nodes via event_id."""
    s = store_with_entities
    ev_id = s.create_event(
        event_type="sanction_imposed", tick=30.0, severity="heavy",
        source_eid=1, target_eid=2, origin="scenario", payload="{}",
    )
    s.add_edge("TRADES_WITH", 1, 2, {
        "volume": 500.0, "tariff_rate": 0.0, "dependency_score": 0.3,
        "weight": 0.3, "transfer_fn": "linear_dampened",
        "sectors": "", "created_tick": 0.0, "updated_tick": 0.0,
    }, tick=0.0)
    s.update_edge("TRADES_WITH", 1, 2,
                  {"volume": 380.0, "updated_tick": 30.0},
                  tick=30.0, event_id=ev_id)

    story = s.explain_edge(1, 2, "TRADES_WITH")
    linked = [entry for entry in story if entry["event_id"] == ev_id]
    assert len(linked) >= 1
    entry = linked[0]
    assert entry["event_type"] == "sanction_imposed"
    assert entry["event_origin"] == "scenario"
    assert entry["tick"] == 30.0


def test_edge_history_empty_when_no_mutations(store_with_entities):
    """edge_history returns [] for an edge that was never mutated."""
    assert store_with_entities.edge_history(1, 2, "TRADES_WITH") == []


# ------------------------------------------------------------------
# Phase 6 Task 6: Prediction node + CONFIRMED_BY edge schema
# ------------------------------------------------------------------


def test_prediction_node_schema_and_bulk_create():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_pred_")
    try:
        g.add_entity(0, "A", "country")
        g.add_entity(1, "B", "country")
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0,
            severity="moderate", source_eid=0, target_eid=1,
            origin="scenario", payload="{}",
        )
        rows = [{
            "source_event_id": event_id,
            "target_eid": 1,
            "component": "Economy", "field": "gdp",
            "impact": -1e9, "horizon_days": 30, "confidence": 0.7,
            "path_signature": "SANCTIONS",
            "created_tick": 10.0, "pending_until_tick": 40.0,
        }]
        g.bulk_create_predictions(rows)
        result = g._conn.execute("MATCH (p:Prediction) RETURN COUNT(p)")
        assert int(result.get_next()[0]) == 1
    finally:
        g.close()


def test_confirmed_by_edge_creation():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_confirm_")
    try:
        g.add_entity(0, "A", "country")
        pred_event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="m",
            source_eid=0, target_eid=0, origin="scenario", payload="{}",
        )
        obs_event_id = g.create_event(
            event_type="sanction_imposed", tick=15.0, severity="m",
            source_eid=0, target_eid=0, origin="gdelt", payload="{}",
        )
        g.bulk_create_predictions([{
            "source_event_id": pred_event_id,
            "target_eid": 0, "component": "Economy", "field": "gdp",
            "impact": -1e9, "horizon_days": 30, "confidence": 0.7,
            "path_signature": "SANCTIONS", "created_tick": 10.0,
            "pending_until_tick": 40.0,
        }])
        pred_id = int(g._conn.execute(
            "MATCH (p:Prediction) RETURN p.prediction_id"
        ).get_next()[0])

        g.bulk_create_confirmed_by([{
            "prediction_id": pred_id,
            "observation_event_id": obs_event_id,
            "matched_tick": 15.0,
            "match_strength": 0.85,
            "match_horizon_used": 30,
        }])
        count = int(g._conn.execute(
            "MATCH (:Prediction)-[r:CONFIRMED_BY]->(:Event) RETURN COUNT(r)"
        ).get_next()[0])
        assert count == 1
    finally:
        g.close()


def test_pending_predictions_query():
    from aisim.engine.graph_store import GraphStore

    g = GraphStore.create_temp(prefix="aisim_pending_")
    try:
        g.add_entity(0, "A", "country")
        event_id = g.create_event(
            event_type="sanction_imposed", tick=10.0, severity="m",
            source_eid=0, target_eid=0, origin="scenario", payload="{}",
        )
        g.bulk_create_predictions([
            {"source_event_id": event_id, "target_eid": 0,
             "component": "Economy", "field": "gdp", "impact": -1e9,
             "horizon_days": 30, "confidence": 0.7,
             "path_signature": "SANCTIONS", "created_tick": 10.0,
             "pending_until_tick": 40.0},
            {"source_event_id": event_id, "target_eid": 0,
             "component": "Military", "field": "strength", "impact": -0.1,
             "horizon_days": 90, "confidence": 0.4,
             "path_signature": "SANCTIONS", "created_tick": 10.0,
             "pending_until_tick": 100.0},
        ])
        # At tick 50: only the 90-day one is still pending
        pending = list(g.pending_predictions(current_tick=50.0))
        assert len(pending) == 1
        assert pending[0]["component"] == "Military"
    finally:
        g.close()
