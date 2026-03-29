from aisim.engine.clock import SimulationClock


def test_clock_initial_time():
    clock = SimulationClock()
    assert clock.now == 0.0


def test_clock_schedule_and_advance():
    clock = SimulationClock()
    processed = []
    clock.schedule(5.0, priority=1, callback=lambda t: processed.append(t))
    clock.schedule(3.0, priority=1, callback=lambda t: processed.append(t))
    clock.advance_to(6.0)
    assert processed == [3.0, 5.0]
    assert clock.now == 6.0


def test_clock_priority_ordering():
    clock = SimulationClock()
    order = []
    clock.schedule(5.0, priority=2, callback=lambda t: order.append("heartbeat"))
    clock.schedule(5.0, priority=1, callback=lambda t: order.append("event"))
    clock.schedule(5.0, priority=0, callback=lambda t: order.append("urgent"))
    clock.advance_to(6.0)
    assert order == ["urgent", "event", "heartbeat"]


def test_clock_step_processes_one_event():
    clock = SimulationClock()
    processed = []
    clock.schedule(1.0, priority=1, callback=lambda t: processed.append(1.0))
    clock.schedule(2.0, priority=1, callback=lambda t: processed.append(2.0))
    clock.step()
    assert processed == [1.0]
    assert clock.now == 1.0


def test_clock_peek_returns_next_time():
    clock = SimulationClock()
    clock.schedule(7.5, priority=1, callback=lambda t: None)
    assert clock.peek() == 7.5


def test_clock_peek_empty_returns_inf():
    clock = SimulationClock()
    assert clock.peek() == float("inf")
