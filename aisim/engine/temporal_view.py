from __future__ import annotations

from typing import TYPE_CHECKING

from aisim.engine.checkpoint_writer import CheckpointManager

if TYPE_CHECKING:
    from aisim.engine.graph_store import GraphStore


# Structural edge properties — kept in sync with GraphStore._init_schema.
# Each entry lists the property columns that may appear on an edge of
# that type in a checkpoint or a log row. Used to project checkpoint
# records into full property dicts and to decide what minimum values to
# use when replaying a "create" mutation (the log doesn't store the full
# initial property set — subsequent "update" mutations fill it in).
_EDGE_PROPS: dict[str, list[str]] = {
    "TRADES_WITH": [
        "volume", "tariff_rate", "dependency_score", "weight",
        "transfer_fn", "sectors", "created_tick", "updated_tick",
    ],
    "ALLIED_WITH": [
        "alliance_type", "strength", "binding", "weight",
        "created_tick", "updated_tick",
    ],
    "RIVALS": [
        "tension", "weight", "immutable", "created_tick", "updated_tick",
    ],
    "SANCTIONS": [
        "severity", "target_sectors", "weight",
        "created_tick", "updated_tick",
    ],
    "SUPPLIES": [
        "commodity", "volume", "dependency", "weight",
        "created_tick", "updated_tick",
    ],
    "CULTURAL_TIES": [
        "affinity", "bloc", "weight", "created_tick",
    ],
    "INFLUENCES": [
        "influence_type", "strength", "weight",
        "created_tick", "updated_tick",
    ],
    "BORDERS": [
        "contested", "shared_resources", "weight", "created_tick",
    ],
}

# String-valued property columns — default to empty string on minimal
# create-replay. Everything NOT in this set and NOT in _BOOL_PROPS is
# treated as numeric and defaults to 0.0.
_STRING_PROPS: frozenset[str] = frozenset({
    "transfer_fn", "sectors", "alliance_type", "severity", "commodity",
    "bloc", "influence_type", "target_sectors", "shared_resources",
})

_BOOL_PROPS: frozenset[str] = frozenset({
    "binding", "immutable", "contested",
})


def build_temporal_view(
    source: "GraphStore",
    tick: float,
    checkpoint_dir: str,
    dest_dir: str | None = None,
) -> "GraphStore":
    """Materialize the graph state at `tick` into a Kuzu DB.

    Two modes:

    * **Lightweight (default, dest_dir=None):** Creates a self-cleaning
      GraphStore in a TemporaryDirectory. The returned store owns the
      temp dir; cleanup happens automatically on GC / process exit, or
      explicitly via ``.close()``.

    * **Persistent (dest_dir given):** Materializes into the caller-
      specified Kuzu directory at ``dest_dir``. The directory is created
      if it does not exist. The lifecycle of the directory is owned by
      the caller — ``.close()`` releases the Kuzu connection but does
      NOT delete the directory.

    Algorithm:
      1. Locate the nearest checkpoint <= tick. If none, start with no edges.
      2. Create the target GraphStore (temp or persistent, per mode).
      3. Copy all Entity nodes from the source graph (entities persist
         across ticks — not part of the mutation model).
      4. Insert edges from the checkpoint into the new store, bypassing
         the mutation log so the reconstruction doesn't generate its own
         log rows.
      5. Query the source's mutation log for rows with
         checkpoint_tick < mutation.tick <= tick, sorted by tick ASC and
         mutation_id ASC (the within-tick ordering tiebreak).
      6. Replay each mutation against the new store (create / update /
         dissolve) — again bypassing the log.

    Returns the new GraphStore.
    """
    from aisim.engine.graph_store import GraphStore  # local import to avoid cycle

    manager = CheckpointManager(checkpoint_dir)
    ckpt_tick = manager.nearest_before(tick)

    if dest_dir is None:
        view = GraphStore.create_temp(prefix="aisim_temporal_")
    else:
        import os as _os
        _os.makedirs(dest_dir, exist_ok=True)
        view = GraphStore(dest_dir)

    # 3. Copy Entity nodes from source
    src_entities = source._conn.execute(
        "MATCH (e:Entity) RETURN e.eid, e.name, e.entity_type"
    )
    while src_entities.has_next():
        row = src_entities.get_next()
        view.add_entity(int(row[0]), row[1], row[2])

    # 4. Insert checkpoint edges (bypass the mutation logger —
    #    checkpoint restore should not produce its own log rows).
    if ckpt_tick is not None:
        edges = manager.load(ckpt_tick)
        for e in edges:
            et = e.get("edge_type")
            if et not in _EDGE_PROPS:
                continue
            src_eid = e.get("source_eid")
            tgt_eid = e.get("target_eid")
            if src_eid is None or tgt_eid is None:
                continue
            props = {k: e[k] for k in _EDGE_PROPS[et] if k in e}
            _silent_add_edge(view, et, int(src_eid), int(tgt_eid), props)

    # 5. Replay mutations from source's log.
    #    Include everything up to (and including) `tick`. When we have
    #    a checkpoint, only replay mutations STRICTLY AFTER the checkpoint
    #    tick (the checkpoint already reflects state at tick=ckpt_tick).
    if ckpt_tick is not None:
        result = source._conn.execute(
            "MATCH (m:Mutation) "
            "WHERE m.tick > $lo AND m.tick <= $hi "
            "RETURN m.edge_type, m.source_eid, m.target_eid, "
            "m.field, m.old_value, m.new_value, m.action, m.tick "
            "ORDER BY m.tick ASC, m.mutation_id ASC",
            {"lo": float(ckpt_tick), "hi": float(tick)},
        )
    else:
        result = source._conn.execute(
            "MATCH (m:Mutation) "
            "WHERE m.tick <= $hi "
            "RETURN m.edge_type, m.source_eid, m.target_eid, "
            "m.field, m.old_value, m.new_value, m.action, m.tick "
            "ORDER BY m.tick ASC, m.mutation_id ASC",
            {"hi": float(tick)},
        )

    while result.has_next():
        row = result.get_next()
        _replay_mutation(
            view,
            edge_type=row[0],
            source_eid=int(row[1]),
            target_eid=int(row[2]),
            field=row[3],
            new_value=row[5],
            action=row[6],
        )

    return view


def _silent_add_edge(
    view: "GraphStore",
    edge_type: str,
    source_eid: int,
    target_eid: int,
    props: dict,
) -> None:
    """Insert an edge bypassing the mutation log (for checkpoint restore
    and mutation replay). Does what add_edge does, minus the
    _log_mutation call."""
    prop_str = view._props_to_kuzu_literal(props)
    q = (
        f"MATCH (a:Entity), (b:Entity) "
        f"WHERE a.eid = {int(source_eid)} AND b.eid = {int(target_eid)} "
        f"CREATE (a)-[:{edge_type} {{{prop_str}}}]->(b)"
    )
    view._conn.execute(q)


def _replay_mutation(
    view: "GraphStore",
    edge_type: str,
    source_eid: int,
    target_eid: int,
    field: str,
    new_value,
    action: str,
) -> None:
    """Apply a single log row to the view (without re-logging)."""
    if edge_type not in _EDGE_PROPS:
        return

    if action == "create":
        # The log doesn't store the full initial property set, just
        # signals "this edge came into existence". Create a minimal
        # edge with default-safe values; subsequent update mutations
        # will fill in real field values. For edges that are never
        # updated, properties remain at defaults — acceptable for
        # Phase 4 MVP since cascade/analyst queries key off relationship
        # existence and key field values (which updates will populate).
        minimal_props: dict = {}
        for k in _EDGE_PROPS[edge_type]:
            if k in _STRING_PROPS:
                minimal_props[k] = ""
            elif k in _BOOL_PROPS:
                minimal_props[k] = False
            else:
                minimal_props[k] = 0.0
        _silent_add_edge(view, edge_type, source_eid, target_eid,
                         minimal_props)
        return

    if action == "dissolve":
        view._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt DELETE r",
            {"src": int(source_eid), "tgt": int(target_eid)},
        )
        return

    if action == "update":
        # Only apply numeric-field updates (which is all the log stores).
        if not field:
            return
        try:
            new_val = float(new_value)
        except (TypeError, ValueError):
            return
        view._conn.execute(
            f"MATCH (a:Entity)-[r:{edge_type}]->(b:Entity) "
            f"WHERE a.eid = $src AND b.eid = $tgt "
            f"SET r.{field} = $val",
            {"src": int(source_eid), "tgt": int(target_eid),
             "val": new_val},
        )
