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
    first = s.next()
    assert first.time == 7.0
    assert s.peek() == 14.0
    second = s.next()
    assert second.time == 14.0
    assert s.peek() == 21.0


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
    assert ticks[:6] == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert types[:6] == ["economic_daily_update"] * 6
    assert {ticks[6], ticks[7]} == {7.0}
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
