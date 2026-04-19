from __future__ import annotations

"""
Relationship-mutation handlers for events that should reshape the graph.

Each handler is a function ``(event: SimEvent, world: World) -> None`` that
mutates graph edges based on the event's semantics.  Registered handlers
fire after an event is dispatched and after any ConsequenceEngine cascade
so they see final event state.

Investigation findings (Phase 7 — based on graph_store.py + temporal_view.py):

* Kuzu stores edges as typed relationship tables (TRADES_WITH, RIVALS, etc.).
  There is no MERGE / ON MATCH SET idiom — edges are created with CREATE and
  updated with SET.

* The temporal view is reconstruction-based: a Mutation log table records
  every create / update / dissolve action with (edge_type, source_eid,
  target_eid, field, old_value, new_value, tick, action).  state_at(tick)
  replays these rows forward from the nearest checkpoint.

* Each edge type uses a different property as its "strength signal":
    TRADES_WITH   → weight
    ALLIED_WITH   → strength
    RIVALS        → tension
    SANCTIONS     → weight
    SUPPLIES      → weight
    CULTURAL_TIES → affinity
    INFLUENCES    → strength
    BORDERS       → weight

  The temporal router (api_server/routers/temporal.py) reads the correct
  property per edge type and returns it as ``strength`` in the snapshot.

* upsert_relationship / attenuate_relationship / set_relationship_strength
  are new methods on GraphStore that:
    1. Read the current strength value.
    2. Compute the new value (delta / factor / absolute).
    3. Write back via add_edge (new edge) or update_edge (existing edge).
    4. Both calls already write Mutation log rows, so temporal reconstruction
       automatically picks up the change.

  Because the Mutation log stores field + new_value, and update_edge logs
  one row per numeric field updated, strength changes ARE visible through
  state_at(tick).  The integration test (test_relationship_mutations_e2e.py)
  verifies this end-to-end for SANCTIONS edges.

Conventions:
- Handlers never delete edges; they adjust strength.
- Handlers can add new edge types if they don't already exist.
- Handlers are idempotent with respect to replay.
- Payload fields support a severity scale: "mild", "moderate", "heavy",
  "extreme" mapped to strength deltas 0.2, 0.5, 0.8, 1.0.

Strength semantics for each relationship type (0..1):
- TRADES_WITH   — trade flow intensity; 0 = no trade, 1 = total
- ALLIED_WITH   — alliance strength; 0 = no treaty, 1 = binding mutual defence
- RIVALS        — adversarial tension; 0 = friendly, 1 = hot conflict
- SANCTIONS     — restriction severity; 0 = unrestricted, 1 = total embargo
- SUPPLIES      — dependency strength; 0 = independent, 1 = sole supplier
- CULTURAL_TIES — shared identity; 0 = alien, 1 = deep affinity
- INFLUENCES    — soft-power pull; 0 = no influence, 1 = dominant
- BORDERS       — adjacency; usually 1 (adjacent) or 0 (not);
                  fractional for contested
"""

import logging
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.engine.event_bus import SimEvent
    from aisim.world import World

_log = logging.getLogger(__name__)

SEVERITY_TO_DELTA: dict[str, float] = {
    "mild": 0.2,
    "moderate": 0.5,
    "heavy": 0.8,
    "extreme": 1.0,
}


def _severity(event: "SimEvent") -> float:
    """Extract a numeric delta from the event's severity payload field."""
    s = (
        event.payload.get("severity", "moderate")
        if isinstance(event.payload, dict)
        else "moderate"
    )
    return SEVERITY_TO_DELTA.get(s, 0.5)


# ---------------------------------------------------------------------------
# Individual handlers
# ---------------------------------------------------------------------------


def on_sanction_imposed(event: "SimEvent", world: "World") -> None:
    """Sanctions add/strengthen the SANCTIONS edge, attenuate TRADES_WITH.

    SANCTIONS strength += severity_delta, clamped to [0, 1].
    TRADES_WITH strength *= (1 - severity_delta * 0.6).
    """
    if event.source is None or event.target is None:
        return
    delta = _severity(event)
    g = world.graph
    g.upsert_relationship(
        event.source, event.target, "SANCTIONS",
        strength_delta=delta, tick=event.time,
    )
    # Trade proportionally reduces — 60% of sanction severity is the attenuation
    g.attenuate_relationship(
        event.source, event.target, "TRADES_WITH",
        factor=max(0.0, 1.0 - delta * 0.6), tick=event.time,
    )


def on_sanctions_lifted(event: "SimEvent", world: "World") -> None:
    """Ease SANCTIONS to 20% of their former level; restore partial TRADES_WITH."""
    if event.source is None or event.target is None:
        return
    g = world.graph
    g.attenuate_relationship(
        event.source, event.target, "SANCTIONS",
        factor=0.2, tick=event.time,
    )
    g.upsert_relationship(
        event.source, event.target, "TRADES_WITH",
        strength_delta=0.3, tick=event.time, ceiling=1.0,
    )


def on_war_declared(event: "SimEvent", world: "World") -> None:
    """War: attenuate TRADES_WITH drastically, zero out ALLIED_WITH, spike RIVALS.

    Trade collapses to ~20% of previous level (retains emergency/contraband
    flows but doesn't disappear entirely).
    Alliance is nullified.
    Rivals tension spikes by +0.8.
    """
    if event.source is None or event.target is None:
        return
    g = world.graph
    g.attenuate_relationship(
        event.source, event.target, "TRADES_WITH",
        factor=0.2, tick=event.time,
    )
    g.set_relationship_strength(
        event.source, event.target, "ALLIED_WITH",
        to_strength=0.0, tick=event.time,
    )
    g.upsert_relationship(
        event.source, event.target, "RIVALS",
        strength_delta=0.8, tick=event.time,
    )


def on_ceasefire(event: "SimEvent", world: "World") -> None:
    """Ceasefire: soften RIVALS to 40% of current level, restore modest TRADES_WITH."""
    if event.source is None or event.target is None:
        return
    g = world.graph
    g.attenuate_relationship(
        event.source, event.target, "RIVALS",
        factor=0.4, tick=event.time,
    )
    g.upsert_relationship(
        event.source, event.target, "TRADES_WITH",
        strength_delta=0.2, tick=event.time, ceiling=0.6,
    )


def on_alliance_formed(event: "SimEvent", world: "World") -> None:
    """New alliance — strengthens ALLIED_WITH, slightly reduces RIVALS tension."""
    if event.source is None or event.target is None:
        return
    g = world.graph
    g.upsert_relationship(
        event.source, event.target, "ALLIED_WITH",
        strength_delta=_severity(event), tick=event.time,
    )
    g.attenuate_relationship(
        event.source, event.target, "RIVALS",
        factor=0.6, tick=event.time,
    )


def on_trade_deal_signed(event: "SimEvent", world: "World") -> None:
    """New trade accord — strengthens TRADES_WITH by half the severity delta."""
    if event.source is None or event.target is None:
        return
    g = world.graph
    g.upsert_relationship(
        event.source, event.target, "TRADES_WITH",
        strength_delta=_severity(event) * 0.5, tick=event.time,
    )


# ---------------------------------------------------------------------------
# Registry and dispatcher
# ---------------------------------------------------------------------------

RELATIONSHIP_MUTATION_HANDLERS: dict[str, Callable] = {
    "sanction_imposed":  on_sanction_imposed,
    "sanctions_lifted":  on_sanctions_lifted,
    "war_declared":      on_war_declared,
    "ceasefire":         on_ceasefire,
    "alliance_formed":   on_alliance_formed,
    "trade_deal_signed": on_trade_deal_signed,
}


def apply_mutation(event: "SimEvent", world: "World") -> None:
    """Dispatch *event* to its registered mutation handler, if any exists.

    Called after every non-scheduled event is dispatched and the
    ConsequenceEngine cascade completes.  Swallows all exceptions so that
    graph-mutation failures never crash the simulation.
    """
    handler = RELATIONSHIP_MUTATION_HANDLERS.get(event.event_type)
    if handler is None:
        return
    try:
        handler(event, world)
    except Exception:
        _log.exception(
            "Relationship mutation failed for event %s", event.event_type
        )
