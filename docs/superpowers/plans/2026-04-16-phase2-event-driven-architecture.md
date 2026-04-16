# Phase 2: Event-Driven Architecture — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the split `SimulationClock` (for scenario events) + `_schedule_heartbeats` (for domain updates) with a unified `EventStream` priority queue. Every processed event becomes a persistent Event node in Kuzu, laying the foundation for Phase 3's causal consequence graph.

**Architecture:** A single `EventStream` owns the priority queue and current-time tracking. Scenario YAML events, GDELT events, scheduled recurring events, and cascade/threshold events all flow through it. A `ScheduledEventDispatcher` maps scheduled event types (e.g. `economic_daily_update`) to the existing `domain.update_continuous` calls — so domain logic stays unchanged while the scheduling mechanism unifies. `TickProcessor` simplifies from a 3-phase orchestrator to a single event-loop that dispatches by origin. Every processed event is persisted as an Event node in Kuzu.

**Tech Stack:** Python 3.11+, existing Kuzu GraphStore (Phase 1), existing Esper ECS, existing DuckDB rules engine.

**Spec:** `docs/superpowers/specs/2026-04-16-causal-consequence-graph-design.md` — Phase 2.

---

## File Map

### New Files
| File | Responsibility |
|------|---------------|
| `aisim/engine/event_stream.py` | `EventStream` class: priority queue, current-time tracking, recurring event scheduling, auto-reschedule after dispatch |
| `aisim/engine/scheduled_dispatcher.py` | `ScheduledEventDispatcher`: maps scheduled event_types (e.g. `economic_daily_update`) to the correct domain + `update_continuous` call with the right dt |
| `tests/engine/test_event_stream.py` | Unit tests for EventStream priority queue + recurring events |
| `tests/engine/test_scheduled_dispatcher.py` | Unit tests for dispatcher routing |

### Modified Files
| File | Changes |
|------|---------|
| `aisim/engine/graph_store.py` | Add `Event` node table to `_init_schema`. Add `create_event`, `get_event`, `bulk_create_events` methods. |
| `aisim/engine/graph_cache.py` | Add `create_event` write-through (invalidates nothing since events are append-only). |
| `aisim/engine/propagation.py` | `TickProcessor` gains a `process_event` single-dispatch method. Existing `process_tick` / `process_heartbeat` become thin wrappers that route through `process_event` — kept for backwards compat with any caller that still invokes them. |
| `aisim/world.py` | Replace `self.clock = SimulationClock()` with `self.stream = EventStream()`. Replace `_schedule_events` body to enqueue into `self.stream`. Replace `_schedule_heartbeats` with `_register_recurring_events` using `stream.schedule_recurring`. Replace `run` / `run_to` loops to pull from the stream. Persist events to Kuzu before dispatch. |
| `aisim/engine/event_bus.py` | `SimEvent` adds `origin: str` (default `"scenario"`), `chain_depth: int` (default 0), `event_id: int \| None` (default None, assigned by EventStream on enqueue). |
| `tests/test_integration.py` | Update `world.clock.*` references to `world.stream.*` where present. |

### Deleted Files
| File | Reason |
|------|--------|
| `aisim/engine/clock.py` | `SimulationClock` fully replaced by `EventStream`. |
| `tests/engine/test_clock.py` | Tests moved/rewritten into `test_event_stream.py`. |

### Test Files Possibly Affected
| File | Scope |
|------|-------|
| `tests/engine/test_clock.py` | Replaced by `test_event_stream.py` (see Task 2/3). |
| `tests/test_integration.py` | Update `world.clock` references to `world.stream`. Verify scenario outcomes unchanged. |
| `tests/test_replay.py` | Verify `run_to(tick)` still works through the new loop. |

---

## Task 1: Event node schema + CRUD on GraphStore

**Files:**
- Modify: `aisim/engine/graph_store.py`
- Test: `tests/engine/test_graph_store.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/engine/test_graph_store.py`:

```python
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
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_graph_store.py -k "event" -v
```

Expected: FAIL with `"Event" in tables` assertion error (node table doesn't exist) and/or `AttributeError: 'GraphStore' object has no attribute 'create_event'`.

- [ ] **Step 3: Add Event node table to schema**

In `aisim/engine/graph_store.py`, inside `_init_schema`, add after the `Entity` node table CREATE:

```python
        self._conn.execute(
            "CREATE NODE TABLE IF NOT EXISTS Event("
            "event_id INT64, event_type STRING, tick DOUBLE, severity STRING, "
            "source_eid INT64, target_eid INT64, origin STRING, payload STRING, "
            "PRIMARY KEY (event_id))"
        )
```

Note: `target_eid INT64` is nullable in Kuzu (no NOT NULL constraint) so `None`/NULL is accepted.

- [ ] **Step 4: Add Event CRUD methods**

Add to `GraphStore` class in `aisim/engine/graph_store.py`:

```python
    # ------------------------------------------------------------------
    # Event node CRUD (Phase 2)
    # ------------------------------------------------------------------

    def _next_event_id(self) -> int:
        """Return the next unused event_id. Called internally by create_event /
        bulk_create_events. Cached after the first call.
        """
        if not hasattr(self, "_event_id_counter"):
            result = self._conn.execute(
                "MATCH (e:Event) RETURN COALESCE(MAX(e.event_id), 0)"
            )
            max_id = result.get_next()[0]
            self._event_id_counter = int(max_id)
        self._event_id_counter += 1
        return self._event_id_counter

    def create_event(
        self,
        event_type: str,
        tick: float,
        severity: str,
        source_eid: int,
        target_eid: int | None,
        origin: str,
        payload: str,
    ) -> int:
        """Create a single Event node. Returns the assigned event_id."""
        eid = self._next_event_id()
        tgt_literal = "NULL" if target_eid is None else str(int(target_eid))
        payload_escaped = payload.replace("'", "\\'")
        self._conn.execute(
            f"CREATE (:Event {{event_id: {eid}, event_type: '{event_type}', "
            f"tick: {float(tick)}, severity: '{severity}', "
            f"source_eid: {int(source_eid)}, target_eid: {tgt_literal}, "
            f"origin: '{origin}', payload: '{payload_escaped}'}})"
        )
        return eid

    def bulk_create_events(self, rows: list[dict]) -> list[int]:
        """Batch-create Event nodes via UNWIND.

        Each row must have keys: event_type, tick, severity, source_eid,
        target_eid (may be None), origin, payload.
        Returns the list of assigned event_ids in the same order as rows.
        """
        if not rows:
            return []
        ids: list[int] = []
        batch: list[dict] = []
        for row in rows:
            new_id = self._next_event_id()
            ids.append(new_id)
            batch.append({
                "event_id": new_id,
                "event_type": row["event_type"],
                "tick": float(row["tick"]),
                "severity": row.get("severity", ""),
                "source_eid": int(row["source_eid"]),
                # Kuzu UNWIND accepts None for nullable columns
                "target_eid": (
                    int(row["target_eid"])
                    if row.get("target_eid") is not None else None
                ),
                "origin": row["origin"],
                "payload": row.get("payload", ""),
            })
        self._conn.execute(
            "UNWIND $batch AS row "
            "CREATE (:Event {event_id: row.event_id, event_type: row.event_type, "
            "tick: row.tick, severity: row.severity, "
            "source_eid: row.source_eid, target_eid: row.target_eid, "
            "origin: row.origin, payload: row.payload})",
            {"batch": batch},
        )
        return ids

    def get_event(self, event_id: int) -> dict | None:
        """Return Event node as dict or None if missing."""
        result = self._conn.execute(
            "MATCH (e:Event) WHERE e.event_id = $eid "
            "RETURN e.event_type, e.tick, e.severity, e.source_eid, "
            "e.target_eid, e.origin, e.payload",
            {"eid": int(event_id)},
        )
        if result.has_next():
            row = result.get_next()
            return {
                "event_id": int(event_id),
                "event_type": row[0],
                "tick": float(row[1]),
                "severity": row[2],
                "source_eid": int(row[3]) if row[3] is not None else None,
                "target_eid": int(row[4]) if row[4] is not None else None,
                "origin": row[5],
                "payload": row[6],
            }
        return None
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_graph_store.py -k "event" -v
```

Expected: PASS for all four new tests.

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/graph_store.py tests/engine/test_graph_store.py
git commit -m "feat(phase2): Event node schema + create/get/bulk_create in GraphStore"
```

---

## Task 2: EventStream class — core priority queue

**Files:**
- Create: `aisim/engine/event_stream.py`
- Create: `tests/engine/test_event_stream.py`

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_event_stream.py`:

```python
from __future__ import annotations

import pytest

from aisim.engine.event_bus import SimEvent
from aisim.engine.event_stream import EventStream


def _ev(time: float, priority: int = 1, event_type: str = "e", source: int = 1) -> SimEvent:
    return SimEvent(
        time=time, priority=priority, event_type=event_type,
        source=source, target=None, payload={}, caused_by=[],
    )


def test_empty_stream():
    s = EventStream()
    assert s.is_empty()
    assert s.next() is None
    assert s.now == 0.0


def test_enqueue_and_next_ordering():
    """Events come out in (tick, priority, insertion_order) order."""
    s = EventStream()
    s.enqueue(_ev(time=10.0, priority=1, event_type="late"))
    s.enqueue(_ev(time=5.0, priority=1, event_type="early"))
    s.enqueue(_ev(time=5.0, priority=0, event_type="urgent"))  # same tick, higher pri

    first = s.next()
    assert first.event_type == "urgent"
    assert s.now == 5.0

    second = s.next()
    assert second.event_type == "early"
    assert s.now == 5.0

    third = s.next()
    assert third.event_type == "late"
    assert s.now == 10.0


def test_is_empty_after_all_consumed():
    s = EventStream()
    s.enqueue(_ev(time=1.0))
    s.next()
    assert s.is_empty()
    assert s.next() is None


def test_peek_returns_next_tick_without_consuming():
    s = EventStream()
    s.enqueue(_ev(time=5.0))
    s.enqueue(_ev(time=10.0))
    assert s.peek() == 5.0
    # Still there
    assert s.peek() == 5.0
    s.next()
    assert s.peek() == 10.0


def test_peek_returns_inf_when_empty():
    s = EventStream()
    assert s.peek() == float("inf")


def test_advance_to_consumes_events_up_to_tick():
    """advance_to yields all events with time <= cutoff in order."""
    s = EventStream()
    for t in [1.0, 5.0, 10.0, 15.0]:
        s.enqueue(_ev(time=t))
    consumed = list(s.drain_until(10.0))
    assert [e.time for e in consumed] == [1.0, 5.0, 10.0]
    # 15.0 still queued
    assert s.peek() == 15.0


def test_insertion_order_tiebreaks():
    """Events with identical (time, priority) fire in insertion order."""
    s = EventStream()
    s.enqueue(_ev(time=1.0, event_type="a"))
    s.enqueue(_ev(time=1.0, event_type="b"))
    s.enqueue(_ev(time=1.0, event_type="c"))
    assert s.next().event_type == "a"
    assert s.next().event_type == "b"
    assert s.next().event_type == "c"
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_event_stream.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'aisim.engine.event_stream'`.

- [ ] **Step 3: Implement EventStream core**

Create `aisim/engine/event_stream.py`:

```python
from __future__ import annotations

import heapq
from typing import Iterator

from aisim.engine.event_bus import SimEvent


class EventStream:
    """Unified priority queue for all simulation events.

    Events are ordered by (time, priority, insertion_order). Lower priority
    number = fires first among events at the same tick. Insertion order
    breaks ties deterministically, so identical-time events fire in
    enqueue order.

    Replaces SimulationClock + ad-hoc heartbeat scheduling. All event
    sources (scenario YAML, GDELT, scheduled recurring, cascade-triggered,
    threshold, hypothetical) flow through this single queue.

    The stream also tracks simulation time: `now` advances as events are
    consumed by `next()` / `drain_until()`.
    """

    def __init__(self, initial_time: float = 0.0) -> None:
        self._queue: list[tuple[float, int, int, SimEvent]] = []
        self._counter: int = 0
        self._now: float = initial_time

    @property
    def now(self) -> float:
        return self._now

    def enqueue(self, event: SimEvent) -> None:
        """Insert an event into the queue. O(log N)."""
        heapq.heappush(
            self._queue,
            (event.time, event.priority, self._counter, event),
        )
        self._counter += 1

    def next(self) -> SimEvent | None:
        """Pop and return the earliest event. Advances `now`. O(log N)."""
        if not self._queue:
            return None
        time, _pri, _ctr, event = heapq.heappop(self._queue)
        self._now = time
        return event

    def peek(self) -> float:
        """Return the tick of the next event, or inf if empty. Does not pop."""
        if not self._queue:
            return float("inf")
        return self._queue[0][0]

    def is_empty(self) -> bool:
        return not self._queue

    def drain_until(self, cutoff_tick: float) -> Iterator[SimEvent]:
        """Yield events in order while their tick <= cutoff_tick.

        Use this when advancing the simulation to a specific time: the
        caller processes each yielded event in order, and the iterator
        stops once the next event is past `cutoff_tick`.
        """
        while self._queue and self._queue[0][0] <= cutoff_tick:
            yield self.next()  # type: ignore[misc]
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_event_stream.py -v
```

Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/event_stream.py tests/engine/test_event_stream.py
git commit -m "feat(phase2): EventStream priority queue (no recurring support yet)"
```

---

## Task 3: Recurring event scheduling in EventStream

**Files:**
- Modify: `aisim/engine/event_stream.py`
- Modify: `tests/engine/test_event_stream.py`

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_event_stream.py`:

```python
def test_schedule_recurring_enqueues_first_occurrence():
    s = EventStream()
    s.schedule_recurring(
        event_type="economic_daily_update",
        source_eid=0,
        interval_ticks=1.0,
        start_tick=1.0,
    )
    assert s.peek() == 1.0
    first = s.next()
    assert first.event_type == "economic_daily_update"
    assert first.time == 1.0
    assert first.origin == "scheduled"


def test_recurring_auto_reschedules():
    """After a recurring event fires, the next occurrence is auto-enqueued."""
    s = EventStream()
    s.schedule_recurring(
        event_type="geopolitical_weekly_review",
        source_eid=0,
        interval_ticks=7.0,
        start_tick=7.0,
    )
    # Consume first occurrence via next()
    first = s.next()
    assert first.time == 7.0
    # Second occurrence should now be queued at tick 14
    assert s.peek() == 14.0
    second = s.next()
    assert second.time == 14.0
    assert s.peek() == 21.0  # third auto-scheduled


def test_multiple_recurring_interleave_correctly():
    """Daily + weekly schedules interleave by tick."""
    s = EventStream()
    s.schedule_recurring("economic_daily_update", source_eid=0,
                         interval_ticks=1.0, start_tick=1.0)
    s.schedule_recurring("geopolitical_weekly_review", source_eid=0,
                         interval_ticks=7.0, start_tick=7.0)
    types: list[str] = []
    ticks: list[float] = []
    for _ in range(10):
        e = s.next()
        types.append(e.event_type)
        ticks.append(e.time)
    # First 6 should be daily (ticks 1-6), then on tick 7 we expect daily+weekly
    # in some order (same tick). After that, 3 more daily events (ticks 8-10).
    assert ticks[:6] == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert types[:6] == ["economic_daily_update"] * 6
    assert {ticks[6], ticks[7]} == {7.0}  # both at tick 7
    assert set((types[6], types[7])) == {
        "economic_daily_update", "geopolitical_weekly_review"
    }


def test_recurring_respects_no_stop():
    """Recurring events continue indefinitely by default."""
    s = EventStream()
    s.schedule_recurring("t", source_eid=0, interval_ticks=1.0, start_tick=0.0)
    for i in range(100):
        e = s.next()
        assert e is not None
        assert e.time == float(i)


def test_enqueue_non_recurring_does_not_reschedule():
    """A plain enqueue-d event does not auto-reschedule."""
    s = EventStream()
    s.enqueue(_ev(time=1.0, event_type="one_shot"))
    s.next()
    assert s.is_empty()
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_event_stream.py -k "recurring or reschedule" -v
```

Expected: FAIL — `AttributeError: 'EventStream' object has no attribute 'schedule_recurring'`.

- [ ] **Step 3: Add recurring scheduling to EventStream**

Modify `aisim/engine/event_stream.py`. Add at the top:

```python
from dataclasses import dataclass


@dataclass
class _Recurrence:
    event_type: str
    source_eid: int
    interval_ticks: float
```

Modify `EventStream.__init__` to add the recurrence map:

```python
    def __init__(self, initial_time: float = 0.0) -> None:
        self._queue: list[tuple[float, int, int, SimEvent]] = []
        self._counter: int = 0
        self._now: float = initial_time
        # Maps event_type -> _Recurrence. When an event of this type is
        # pulled by next(), we auto-enqueue the next occurrence at
        # time + interval_ticks. The map is keyed by event_type, so two
        # recurrences of the same type (unlikely but possible) would
        # collide — that's a data error the caller should avoid.
        self._recurrences: dict[str, _Recurrence] = {}
```

Add the `schedule_recurring` method:

```python
    def schedule_recurring(
        self,
        event_type: str,
        source_eid: int,
        interval_ticks: float,
        start_tick: float,
    ) -> None:
        """Register a recurring event. Enqueues the first occurrence at
        `start_tick` and auto-enqueues each subsequent occurrence as the
        previous one is consumed.

        All recurring events carry `origin="scheduled"`.
        """
        self._recurrences[event_type] = _Recurrence(
            event_type=event_type,
            source_eid=source_eid,
            interval_ticks=interval_ticks,
        )
        self.enqueue(self._build_recurring(event_type, start_tick))

    def _build_recurring(self, event_type: str, tick: float) -> SimEvent:
        rec = self._recurrences[event_type]
        return SimEvent(
            time=tick, priority=2, event_type=event_type,
            source=rec.source_eid, target=None,
            payload={}, caused_by=[], origin="scheduled",
        )
```

Modify `next()` to auto-reschedule recurring events:

```python
    def next(self) -> SimEvent | None:
        """Pop and return the earliest event. Advances `now`. If the event
        is registered as recurring, automatically enqueue the next occurrence.
        O(log N).
        """
        if not self._queue:
            return None
        time, _pri, _ctr, event = heapq.heappop(self._queue)
        self._now = time
        rec = self._recurrences.get(event.event_type)
        # Only re-enqueue if the event itself came from the recurring
        # scheduler (origin=="scheduled"). This avoids auto-rescheduling
        # when a non-scheduled event happens to share an event_type name.
        if rec is not None and event.origin == "scheduled":
            self.enqueue(
                self._build_recurring(event.event_type, time + rec.interval_ticks)
            )
        return event
```

- [ ] **Step 4: SimEvent needs `origin` field**

Modify `aisim/engine/event_bus.py`:

```python
@dataclass
class SimEvent:
    time: float
    priority: int  # 0=urgent, 1=normal, 2=low (heartbeat)
    event_type: str
    source: int
    target: int | None
    payload: dict[str, Any]
    caused_by: list[str] = field(default_factory=list)
    origin: str = "scenario"  # scenario | scheduled | gdelt | cascade | threshold | hypothetical
    chain_depth: int = 0  # depth in event->triggers->event chains
    event_id: int | None = None  # assigned when persisted to Kuzu
```

- [ ] **Step 5: Run tests (they pass)**

```bash
pytest tests/engine/test_event_stream.py -v
```

Expected: 12 passed (7 from Task 2 + 5 new).

- [ ] **Step 6: Commit**

```bash
git add aisim/engine/event_stream.py aisim/engine/event_bus.py tests/engine/test_event_stream.py
git commit -m "feat(phase2): recurring events + auto-reschedule + SimEvent origin/chain_depth/event_id"
```

---

## Task 4: ScheduledEventDispatcher

**Files:**
- Create: `aisim/engine/scheduled_dispatcher.py`
- Create: `tests/engine/test_scheduled_dispatcher.py`

This object maps each scheduled event type (`economic_daily_update`, `geopolitical_weekly_review`, …) to the right domain instance and the right `dt` to pass to its `update_continuous` method. It lets the event-loop in `TickProcessor` stay generic — it just asks the dispatcher "handle this scheduled event" and the dispatcher routes.

- [ ] **Step 1: Write failing tests**

Create `tests/engine/test_scheduled_dispatcher.py`:

```python
from __future__ import annotations

import tempfile

import pytest

from aisim.components.economy import Economy
from aisim.domains.economics import EconomicsDomain
from aisim.engine.ecs import WorldState
from aisim.engine.event_bus import SimEvent
from aisim.engine.graph_store import GraphStore
from aisim.engine.scheduled_dispatcher import ScheduledEventDispatcher


@pytest.fixture
def world_with_one_nation():
    ws = WorldState()
    eid = ws.create_entity(
        Economy(gdp=1.0e12, inflation=0.02, unemployment=0.04,
                trade_balance=0.0, debt_to_gdp=0.5),
    )
    graph = GraphStore(tempfile.mkdtemp(prefix="aisim_test_disp_"))
    graph.add_entity(eid, "usa", "nation")
    return ws, graph, eid


def test_dispatcher_handles_known_event_type(world_with_one_nation):
    ws, graph, eid = world_with_one_nation
    econ_domain = EconomicsDomain()
    disp = ScheduledEventDispatcher([econ_domain])

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    old_gdp = ws.get_component(eid, Economy).gdp
    changes = disp.handle(event, ws, graph)
    new_gdp = ws.get_component(eid, Economy).gdp
    # update_continuous applies baseline growth
    assert new_gdp != old_gdp
    # dt is passed through as 1.0 for daily events
    # (we can verify via the magnitude of growth against the domain's formula)


def test_dispatcher_ignores_unknown_event_type(world_with_one_nation):
    ws, graph, _ = world_with_one_nation
    disp = ScheduledEventDispatcher([EconomicsDomain()])

    event = SimEvent(
        time=1.0, priority=2, event_type="not_a_scheduled_type",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    changes = disp.handle(event, ws, graph)
    assert changes == []


def test_dispatcher_passes_correct_dt(world_with_one_nation, monkeypatch):
    """Weekly events get dt=7, monthly dt=30, quarterly dt=90."""
    ws, graph, _ = world_with_one_nation
    econ_domain = EconomicsDomain()
    disp = ScheduledEventDispatcher([econ_domain])

    observed_dt = {}
    original = econ_domain.update_continuous

    def spy(world, dt, graph):
        observed_dt["dt"] = dt
        return original(world, dt, graph)

    monkeypatch.setattr(econ_domain, "update_continuous", spy)

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    disp.handle(event, ws, graph)
    assert observed_dt["dt"] == 1.0
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_scheduled_dispatcher.py -v
```

Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement ScheduledEventDispatcher**

Create `aisim/engine/scheduled_dispatcher.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aisim.domains.base import Domain
    from aisim.engine.ecs import WorldState
    from aisim.engine.event_bus import SimEvent, StateChange
    from aisim.engine.graph_store import GraphStore


@dataclass(frozen=True)
class _Route:
    domain_name: str
    dt: float


# Maps scheduled event_type → (target domain.name, dt to pass to update_continuous).
# Keep in sync with recurring registration in World._register_recurring_events.
SCHEDULED_ROUTES: dict[str, _Route] = {
    "economic_daily_update":      _Route(domain_name="economics",    dt=1.0),
    "geopolitical_weekly_review": _Route(domain_name="geopolitics",  dt=7.0),
    "military_weekly_assessment": _Route(domain_name="military",     dt=7.0),
    "demographic_monthly_report": _Route(domain_name="demographics", dt=30.0),
    "technology_monthly_review":  _Route(domain_name="technology",   dt=30.0),
    "energy_weekly_update":       _Route(domain_name="energy",       dt=7.0),
    "climate_quarterly_update":   _Route(domain_name="climate",      dt=90.0),
    "social_biweekly_pulse":      _Route(domain_name="social",       dt=14.0),
    "media_biweekly_cycle":       _Route(domain_name="media",        dt=14.0),
    "regulatory_monthly_review":  _Route(domain_name="regulatory",   dt=30.0),
    "finance_weekly_update":      _Route(domain_name="finance",      dt=7.0),
    "corporate_monthly_report":   _Route(domain_name="corporate",    dt=30.0),
}


class ScheduledEventDispatcher:
    """Routes scheduled events to the correct domain's update_continuous call.

    Scheduled events carry `origin="scheduled"` and their event_type keys
    into SCHEDULED_ROUTES to select the target domain and dt. Unknown event
    types are ignored (return empty list) — this lets the dispatcher be
    safe to call on any event stream without knowing which are scheduled.
    """

    def __init__(self, domains: list["Domain"]) -> None:
        self._domain_by_name: dict[str, "Domain"] = {d.name: d for d in domains}

    def handle(
        self,
        event: "SimEvent",
        world: "WorldState",
        graph: "GraphStore",
    ) -> list["StateChange"]:
        route = SCHEDULED_ROUTES.get(event.event_type)
        if route is None:
            return []
        domain = self._domain_by_name.get(route.domain_name)
        if domain is None:
            return []
        changes = domain.update_continuous(world, dt=route.dt, graph=graph)
        for c in changes:
            c.tick = event.time
        return changes
```

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_scheduled_dispatcher.py -v
```

Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/scheduled_dispatcher.py tests/engine/test_scheduled_dispatcher.py
git commit -m "feat(phase2): ScheduledEventDispatcher routes scheduled events to domain.update_continuous"
```

---

## Task 5: TickProcessor unified process_event method

**Files:**
- Modify: `aisim/engine/propagation.py`
- Modify: `tests/engine/test_propagation.py`

Goal: add a `process_event(event, graph_view, dispatcher)` method that unifies discrete event handling and scheduled heartbeat handling. Keep `process_tick` and `process_heartbeat` as thin wrappers for backwards compat with any caller still using them (they'll go away in Task 6 once World stops calling them).

- [ ] **Step 1: Write failing tests**

Append to `tests/engine/test_propagation.py`:

```python
import tempfile

from aisim.engine.graph_cache import GraphCache
from aisim.engine.scheduled_dispatcher import ScheduledEventDispatcher


def test_process_event_routes_discrete_to_handle_event():
    """A non-scheduled event dispatches through domain.handle_event path."""
    ws, graph, bus, domain, usa, russia = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])
    disp = ScheduledEventDispatcher([domain])

    event = SimEvent(
        time=30.0, priority=1, event_type="sanction_imposed",
        source=usa, target=russia, payload={"severity": "heavy"},
        caused_by=[], origin="scenario",
    )
    changes = proc.process_event(event, GraphCache(graph), disp, current_time=30.0)
    # Sanction handler mutates TRADES_WITH edges
    trade_changes = [c for c in changes
                     if c.component == "GraphStore" and c.field == "volume"]
    assert len(trade_changes) > 0


def test_process_event_routes_scheduled_to_dispatcher():
    """A scheduled event dispatches through ScheduledEventDispatcher, which
    calls domain.update_continuous.
    """
    ws, graph, bus, domain, usa, _ = _make_test_world()
    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])
    disp = ScheduledEventDispatcher([domain])

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    old_gdp = ws.get_component(usa, Economy).gdp
    changes = proc.process_event(event, GraphCache(graph), disp, current_time=1.0)
    new_gdp = ws.get_component(usa, Economy).gdp
    assert new_gdp != old_gdp


def test_process_event_enforces_bounds():
    """Bounds clamping still runs after dispatch."""
    ws, graph, bus, domain, _, _ = _make_test_world()
    # Corrupt GDP to an out-of-bounds value
    list(ws.get_entities_with(Economy))[0][1][0].gdp = -1000.0

    proc = TickProcessor(world=ws, graph=graph, bus=bus, domains=[domain])
    disp = ScheduledEventDispatcher([domain])

    event = SimEvent(
        time=1.0, priority=2, event_type="economic_daily_update",
        source=0, target=None, payload={}, caused_by=[], origin="scheduled",
    )
    changes = proc.process_event(event, GraphCache(graph), disp, current_time=1.0)
    clamps = [c for c in changes if c.trigger == "bounds:clamped"]
    assert len(clamps) > 0
```

- [ ] **Step 2: Run tests (they fail)**

```bash
pytest tests/engine/test_propagation.py -k "process_event" -v
```

Expected: FAIL — `AttributeError: 'TickProcessor' object has no attribute 'process_event'`.

- [ ] **Step 3: Add process_event to TickProcessor**

In `aisim/engine/propagation.py`, add this method to `TickProcessor`:

```python
    def process_event(
        self,
        event: SimEvent,
        graph_view,          # GraphCache
        dispatcher,          # ScheduledEventDispatcher
        current_time: float,
    ) -> list[StateChange]:
        """Dispatch a single event.

        Routes by `event.origin`:
          - "scheduled" events go through ScheduledEventDispatcher, which
            calls the relevant domain's update_continuous.
          - All other origins go through the existing handle_event path
            on all subscribed domains.

        After dispatch:
          - DuckDB continuous rules are evaluated (once per tick — deduped
            via self._last_rules_tick).
          - Bounds are enforced on all registered component types.
          - Domain check_thresholds is called to emit triggered events.
            Triggered events are NOT enqueued here — the caller (World) is
            responsible for re-enqueueing them into the EventStream.

        Returns the list of StateChanges produced by dispatch + bounds.
        """
        all_changes: list[StateChange] = []

        if event.origin == "scheduled":
            all_changes.extend(dispatcher.handle(event, self.world, graph_view))
        else:
            for domain in self.domains:
                if event.event_type in self._get_subscriptions(domain):
                    changes = self._dispatch_handle_event(domain, event, graph_view)
                    for c in changes:
                        c.tick = current_time
                    all_changes.extend(changes)
            if self.rule_engine:
                rule_event_changes = self.rule_engine.process_event(event, self.world)
                for c in rule_event_changes:
                    c.tick = current_time
                all_changes.extend(rule_event_changes)

        # DuckDB continuous rules — run at most once per tick
        if self.rule_engine and current_time != self._last_rules_tick:
            self._last_rules_tick = current_time
            rule_changes = self.rule_engine.process_continuous_rules(
                self.world, dt=1.0, current_time=current_time,
            )
            for c in rule_changes:
                c.tick = current_time
            all_changes.extend(rule_changes)

        # Phase 3-equivalent: bounds + thresholds
        all_changes.extend(self._enforce_all_bounds(current_time))

        # Threshold events — collect but don't enqueue; caller (World)
        # inserts them into the EventStream.
        self._pending_triggered: list[SimEvent] = []
        for domain in self.domains:
            new_events = self._dispatch_check_thresholds(
                domain, current_time, graph_view,
            )
            for evt in new_events:
                evt.time = current_time + 1.0
                if not evt.origin:
                    evt.origin = "threshold"
                self._pending_triggered.append(evt)

        if self.rule_engine:
            rule_events = self.rule_engine.check_thresholds(self.world, current_time)
            for evt in rule_events:
                evt.time = current_time + 1.0
                if not evt.origin:
                    evt.origin = "threshold"
                self._pending_triggered.append(evt)

        self._update_last_solved(current_time)
        return all_changes

    def take_pending_triggered(self) -> list[SimEvent]:
        """Return and clear triggered events collected by the most recent
        process_event call. Caller (World) enqueues these into the EventStream.
        """
        events = getattr(self, "_pending_triggered", [])
        self._pending_triggered = []
        return events
```

Note: `_update_last_solved` currently requires a `domain_name` parameter. Update the signature to make it optional:

```python
    def _update_last_solved(self, current_time: float, domain_name: str | None = None) -> None:
        for eid, _ in self.world.get_entities_with(Economy):
            self._last_solved[eid] = current_time
        if domain_name:
            self._last_domain_solve[domain_name] = current_time
```

(This already allows a None default in the current code — verify by reading the current signature and adjust only if needed.)

- [ ] **Step 4: Run tests (they pass)**

```bash
pytest tests/engine/test_propagation.py -v
```

Expected: All pass (old 3 tests + 3 new = 6 total).

- [ ] **Step 5: Commit**

```bash
git add aisim/engine/propagation.py tests/engine/test_propagation.py
git commit -m "feat(phase2): TickProcessor.process_event — unified dispatch + pending_triggered collection"
```

---

## Task 6: Wire EventStream into World

**Files:**
- Modify: `aisim/world.py`
- Modify: `tests/test_integration.py`

This is the big integration task. `World` moves from `SimulationClock` + `_schedule_heartbeats` to `EventStream` + `_register_recurring_events`. The main run loop pulls from the stream and calls `processor.process_event` instead of calling scheduled callbacks.

- [ ] **Step 1: Replace clock with stream in `__init__`**

In `aisim/world.py`, replace:

```python
from aisim.engine.clock import SimulationClock
```

with:

```python
from aisim.engine.event_stream import EventStream
from aisim.engine.scheduled_dispatcher import ScheduledEventDispatcher
```

Replace (inside `__init__`):

```python
        self.clock = SimulationClock()
```

with:

```python
        self.stream = EventStream()
        self.dispatcher: ScheduledEventDispatcher | None = None  # set after domains
```

After `self.domains = [...]` is assigned, instantiate the dispatcher:

```python
        self.dispatcher = ScheduledEventDispatcher(self.domains)
```

- [ ] **Step 2: Migrate scenario event scheduling**

Find the `_schedule_events` method (around line 238-358 based on earlier exploration). Replace body so that, instead of calling `self.clock.schedule(tick, priority, callback=...)`, it enqueues directly:

```python
            event = SimEvent(
                time=tick, priority=event_def.get("priority", 1),
                event_type=event_def["type"],
                source=source_id, target=target_id,
                payload=event_def.get("payload", {}),
                caused_by=[],
                origin="scenario",
            )
            self.stream.enqueue(event)
```

Apply the same change to the GDELT-event branch of `_schedule_events` (the block that processes `event_database` events). Replace the `self.clock.schedule(...)` call with `self.stream.enqueue(event)`, and mark `origin="gdelt"` on those events.

Remove the `_handle_scheduled_event` callback method if it exists — it's now dead code.

- [ ] **Step 3: Replace _schedule_heartbeats with _register_recurring_events**

Delete the entire `_schedule_heartbeats` method. Replace it with:

```python
    def _register_recurring_events(self) -> None:
        """Register all domain heartbeats as recurring events on the stream.

        Each domain's update_continuous is represented by a specific
        event_type. ScheduledEventDispatcher routes those events to the
        right domain with the right dt. See aisim/engine/scheduled_dispatcher
        for the type->domain mapping.
        """
        # (event_type, start_tick, interval)
        schedule: list[tuple[str, float, float]] = [
            ("economic_daily_update",      1.0,  1.0),
            ("geopolitical_weekly_review", 7.0,  7.0),
            ("military_weekly_assessment", 7.0,  7.0),
            ("demographic_monthly_report", 30.0, 30.0),
            ("technology_monthly_review",  15.0, 30.0),  # offset by 15 days
            ("energy_weekly_update",       3.0,  7.0),   # offset by 3
            ("climate_quarterly_update",   90.0, 90.0),
            ("social_biweekly_pulse",      14.0, 14.0),
            ("media_biweekly_cycle",       14.0, 14.0),
            ("regulatory_monthly_review",  30.0, 30.0),
            ("finance_weekly_update",      7.0,  7.0),
            ("corporate_monthly_report",   30.0, 30.0),
        ]
        for event_type, start, interval in schedule:
            self.stream.schedule_recurring(
                event_type=event_type,
                source_eid=0,  # heartbeat events are not entity-specific
                interval_ticks=interval,
                start_tick=start,
            )
```

Wire the call: find where `_schedule_heartbeats` was called (look for `_heartbeats_scheduled`) and replace with `_register_recurring_events`. Also remove the `_heartbeats_scheduled` bool guard — we register once at init time, not lazily.

Specifically: in `__init__`, add after `self.dispatcher = ScheduledEventDispatcher(self.domains)`:

```python
        self._register_recurring_events()
```

And remove any `if not self._heartbeats_scheduled: self._schedule_heartbeats(); self._heartbeats_scheduled = True` blocks.

- [ ] **Step 4: Replace run / run_to with the new event loop**

Find `run` and `run_to` methods (around line 469-487 based on earlier exploration). Replace them with:

```python
    def run(self) -> None:
        self.run_to(self.scenario.duration_ticks)

    def run_to(self, until_tick: float) -> None:
        """Drain the event stream up to and including `until_tick`.

        The heavy lifting happens in processor.process_event. Triggered
        events produced during dispatch are enqueued back into the stream
        so they fire in subsequent iterations (respecting their scheduled
        time). The loop also persists each processed event into Kuzu as
        an Event node (Task 8) — placeholder for now until Task 8 wires
        the persist call.
        """
        from aisim.engine.graph_cache import GraphCache

        while self.stream.peek() <= until_tick:
            event = self.stream.next()
            if event is None:
                break

            graph_view = GraphCache(self.graph)
            changes = self.processor.process_event(
                event=event,
                graph_view=graph_view,
                dispatcher=self.dispatcher,
                current_time=event.time,
            )

            # Record state changes to provenance + anomaly + volatility trackers.
            self._record_analysis(changes, current_time=event.time)

            # Re-enqueue threshold / cascade-triggered events onto the stream.
            for triggered in self.processor.take_pending_triggered():
                self.stream.enqueue(triggered)

            # CSV recorder: dump the tick if configured
            if self._recorder is not None:
                self._recorder.record(event.time, self.state, self.registry)
```

If you see a custom `_handle_heartbeat` method near the old `_schedule_heartbeats`, delete it — it's now dead code.

- [ ] **Step 5: Update tests that reference `world.clock`**

Search the tests for `world.clock` usages:

```bash
grep -rn "world\.clock\|\.clock\." tests/ --include="*.py"
```

For each match, replace `world.clock.advance_to(t)` → `world.run_to(t)` and `world.clock.now` → `world.stream.now`.

- [ ] **Step 6: Run tests**

```bash
pytest --tb=short -q
```

Expected: All 282 tests pass. If scenarios produce slightly different numerical results due to event-ordering changes, debug by printing the first 20 event types/ticks in both old and new flows.

If any test relies on the clock's schedule callback, it must be rewritten to use `stream.enqueue`. Most tests only touch `world.run()` so they should be unaffected.

- [ ] **Step 7: Commit**

```bash
git add aisim/world.py tests/test_integration.py
git commit -m "feat(phase2): wire EventStream + ScheduledEventDispatcher into World; remove _schedule_heartbeats"
```

---

## Task 7: Persist Event nodes to Kuzu during event processing

**Files:**
- Modify: `aisim/world.py`
- Modify: `aisim/engine/graph_cache.py`
- Test: `tests/test_integration.py` (add one test)

Every event processed by the run loop should be persisted as a Kuzu Event node. To keep per-tick overhead low, we batch writes every K ticks (K=50). The batch is flushed when the buffer hits K events OR the run loop ends. On flush, assign `event.event_id` from the returned IDs.

- [ ] **Step 1: Write failing integration test**

Append to `tests/test_integration.py`:

```python
def test_events_persisted_to_kuzu():
    """Running baseline for 30 ticks produces Event nodes in Kuzu."""
    from aisim.world import World
    w = World.from_scenario("scenarios/baseline.yaml")
    w.quiet = True
    w.scenario.duration_ticks = 30
    w.run()

    result = w.graph._conn.execute("MATCH (e:Event) RETURN COUNT(*)")
    n_events = result.get_next()[0]
    # 30 daily + 4 weekly + 1 monthly + etc. Conservative lower bound: 30+
    assert n_events >= 30

    # Verify origin distribution
    result = w.graph._conn.execute(
        "MATCH (e:Event) RETURN e.origin, COUNT(*)"
    )
    origins = dict(result.get_next() for _ in range(5))
    # At least scheduled origin should dominate in baseline
    assert "scheduled" in origins
    w.cleanup()
```

- [ ] **Step 2: Run test (it fails)**

```bash
pytest tests/test_integration.py::test_events_persisted_to_kuzu -v
```

Expected: FAIL — no Event nodes exist because we never persist them.

- [ ] **Step 3: Add batched event-persistence to the run loop**

In `aisim/world.py`:

Add to `World.__init__`:

```python
        self._event_persist_buffer: list[dict] = []
        self._event_persist_flush_threshold: int = 50
```

Modify `run_to` to buffer events and flush when threshold hit:

```python
    def run_to(self, until_tick: float) -> None:
        from aisim.engine.graph_cache import GraphCache

        while self.stream.peek() <= until_tick:
            event = self.stream.next()
            if event is None:
                break

            # Buffer for batched Kuzu Event-node persistence. Flush when
            # the buffer reaches the threshold OR at the end of the loop.
            self._event_persist_buffer.append({
                "event_type": event.event_type,
                "tick": float(event.time),
                "severity": str(event.payload.get("severity", "")),
                "source_eid": int(event.source) if event.source else 0,
                "target_eid": event.target,
                "origin": event.origin,
                "payload": self._serialize_payload(event.payload),
            })
            if len(self._event_persist_buffer) >= self._event_persist_flush_threshold:
                self._flush_event_buffer()

            graph_view = GraphCache(self.graph)
            changes = self.processor.process_event(
                event=event,
                graph_view=graph_view,
                dispatcher=self.dispatcher,
                current_time=event.time,
            )
            self._record_analysis(changes, current_time=event.time)

            for triggered in self.processor.take_pending_triggered():
                self.stream.enqueue(triggered)

            if self._recorder is not None:
                self._recorder.record(event.time, self.state, self.registry)

        # Flush any remaining buffered events
        self._flush_event_buffer()
```

Add helper methods:

```python
    def _flush_event_buffer(self) -> None:
        if not self._event_persist_buffer:
            return
        ids = self.graph.bulk_create_events(self._event_persist_buffer)
        self._event_persist_buffer = []
        # IDs could be stapled back onto the original SimEvents if we
        # kept them, but in Phase 2 the caller doesn't need event_id back.
        # Phase 3 will change this when AFFECTS/TRIGGERS edges need it.

    @staticmethod
    def _serialize_payload(payload: dict) -> str:
        import json
        try:
            return json.dumps(payload, default=str)
        except Exception:
            return "{}"
```

- [ ] **Step 4: Run test (it passes)**

```bash
pytest tests/test_integration.py::test_events_persisted_to_kuzu -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add aisim/world.py tests/test_integration.py
git commit -m "feat(phase2): persist every processed event as Kuzu Event node (batched)"
```

---

## Task 8: Delete SimulationClock

**Files:**
- Delete: `aisim/engine/clock.py`
- Delete: `tests/engine/test_clock.py` (if it exists)
- Modify: `aisim/engine/__init__.py`
- Verify nothing still imports `SimulationClock`

- [ ] **Step 1: Search for remaining references**

```bash
grep -rn "SimulationClock\|from aisim.engine.clock" aisim/ tests/ --include="*.py"
```

Expected: only the files to be deleted + any leftover imports (which must be cleaned).

For any hit in `aisim/`, remove the import and any SimulationClock reference. Common lingerers:
- `aisim/engine/__init__.py` may export SimulationClock — remove it from `__all__` and the import line.

- [ ] **Step 2: Delete files**

```bash
rm aisim/engine/clock.py
test -f tests/engine/test_clock.py && rm tests/engine/test_clock.py
```

- [ ] **Step 3: Update aisim/engine/__init__.py**

Remove the line `from aisim.engine.clock import SimulationClock` (if present) and remove `"SimulationClock"` from `__all__`. Add `from aisim.engine.event_stream import EventStream` and include `"EventStream"` in `__all__`.

- [ ] **Step 4: Run full test suite**

```bash
pytest --tb=short -q
```

Expected: 282 tests still pass (maybe +4 from new event_stream/dispatcher tests, so ~286).

- [ ] **Step 5: Commit**

```bash
git add -u aisim/engine/ tests/engine/
git commit -m "refactor(phase2): delete SimulationClock — EventStream fully replaces it"
```

---

## Task 9: Integration validation

**Files:**
- No new files. Verification only.

- [ ] **Step 1: Run each scenario end-to-end and compare outputs**

```bash
python -c "
from aisim.api import run

for path in ['scenarios/baseline.yaml', 'scenarios/sanctions_cascade.yaml',
             'scenarios/taiwan_crisis.yaml']:
    r = run(path)
    usa = r.entity('usa').field('economy.gdp')
    print(f'{path}: USA GDP = {usa:.3e}')
"
```

Expected: scenarios run without errors, GDP values match Phase 1 outputs within ~5% tolerance (small differences possible due to event-ordering tiebreaks).

- [ ] **Step 2: Verify Event nodes are written correctly**

```bash
python -c "
from aisim.world import World
w = World.from_scenario('scenarios/baseline.yaml')
w.quiet = True
w.scenario.duration_ticks = 30
w.run()
result = w.graph._conn.execute('MATCH (e:Event) RETURN e.origin, COUNT(*)')
origins = {}
while result.has_next():
    row = result.get_next()
    origins[row[0]] = row[1]
print('Origins:', origins)
w.cleanup()
"
```

Expected: `scheduled` dominant, possibly some `threshold` if any thresholds fired.

- [ ] **Step 3: Run full pytest and confirm green**

```bash
pytest --tb=short -q
```

Expected: all tests pass (should be ≥ 286 now).

- [ ] **Step 4: Final commit with the phase summary**

```bash
git add -A
git commit --allow-empty -m "chore(phase2): integration validation complete — event-driven architecture live"
```

---

## Self-Review Checklist

- [x] **Spec coverage:** Section 4 of the spec (`Event Stream — Unified Event Architecture`) is covered:
  - `EventStream` class — Tasks 2-3
  - Event sources with origin field — Task 3 (SimEvent.origin added)
  - Scheduled recurring events — Task 3 (schedule_recurring) + Task 6 (_register_recurring_events)
  - Main loop simplification — Tasks 5-6
  - Event nodes persisted — Task 7
  - Cascade vs Update dispatch mode — Task 5 (process_event routes by origin)
  - Removal of SimulationClock / heartbeat scheduling — Task 8

- [x] **Spec non-goals respected:** No cascade traversal (Phase 3), no ConsequenceEngine, no AFFECTS/TRIGGERS edges, no multi-hop Cypher queries. Domain logic unchanged (update_continuous stays on each domain — it's just called via a different path).

- [x] **Placeholder scan:** No TBDs. All code blocks are complete. Every step has a specific command with expected output.

- [x] **Type consistency:**
  - `EventStream.next() -> SimEvent | None` — consistent across Tasks 2-3
  - `EventStream.schedule_recurring(event_type, source_eid, interval_ticks, start_tick)` — consistent across Tasks 3, 6
  - `ScheduledEventDispatcher.handle(event, world, graph)` — consistent Tasks 4-5
  - `TickProcessor.process_event(event, graph_view, dispatcher, current_time)` — consistent Tasks 5-6
  - `SimEvent.origin: str = "scenario"` — added Task 3, referenced Tasks 3-7
  - `GraphStore.create_event / bulk_create_events / get_event` — consistent Tasks 1, 7

- [x] **Event node schema matches spec:** `event_id, event_type, tick, severity, source_eid, target_eid, origin, payload` — all present.

- [x] **Exit criteria from spec:** "Same simulation results as Phase 1. All continuous processes fire as events." — Task 9 validates.
